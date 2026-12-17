/*
 * authentik kdcpolicy module for MIT krb5.
 *
 * A thin shim: for every AS and TGS request krb5kdc is about to answer, it sends the client and
 * server principal names to the authentik Kerberos outpost over a Unix socket and returns the
 * outpost's verdict. All policy lives in the outpost. Any failure here (no socket, timeout,
 * short or malformed reply, unknown verdict) denies the request.
 *
 * Loaded by kdc.conf:
 *
 *     [plugins]
 *         kdcpolicy = {
 *             module = authentik:/opt/krb5/lib/krb5/plugins/kdcpolicy/authentik.so
 *         }
 *
 * krb5kdc looks up the symbol kdcpolicy_authentik_initvt. The outpost sets
 * AUTHENTIK_KDCPOLICY_SOCKET on krb5kdc; without it, init fails and so does KDC startup.
 *
 * Wire format (all integers big-endian):
 *     request:  "AKP1" | kind u8 (1 = AS, 2 = TGS) | client_len u16 | server_len u16
 *               | client | server
 *     response: "AKP1" | verdict u8 (0 allow, 1 client not eligible, 2 service denied,
 *               3 unavailable)
 */

#include <errno.h>
#include <poll.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

#include <kdb.h>
#include <krb5/krb5.h>
#include <krb5/kdcpolicy_plugin.h>
#include <krb5/plugin.h>

#define AKP_ENV "AUTHENTIK_KDCPOLICY_SOCKET"
#define AKP_MAGIC "AKP1"
#define AKP_MAGIC_LEN 4
#define AKP_HEADER_LEN (AKP_MAGIC_LEN + 1 + 2 + 2)
#define AKP_RESPONSE_LEN (AKP_MAGIC_LEN + 1)
#define AKP_MAX_NAME 1024
#define AKP_TIMEOUT_MS 100

#define AKP_KIND_AS 1
#define AKP_KIND_TGS 2

#define AKP_ALLOW 0
#define AKP_CLIENT_NOT_ELIGIBLE 1
#define AKP_SERVICE_DENIED 2
#define AKP_UNAVAILABLE 3

#define AKP_EXPORT __attribute__((visibility("default")))

struct krb5_kdcpolicy_moddata_st {
    struct sockaddr_un addr;
};

static int64_t
monotonic_ms(void)
{
    struct timespec ts;

    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0)
        return 0;
    return (int64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

static int
set_timeouts(int fd)
{
    struct timeval tv = { 0, AKP_TIMEOUT_MS * 1000 };

    if (setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv)) != 0)
        return -1;
    /* Also bounds connect() on Linux AF_UNIX sockets */
    if (setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv)) != 0)
        return -1;
    return 0;
}

/* Send the request and read the one-byte verdict. Returns the verdict byte, or -1 on any error
 * with errno set. Bounded by AKP_TIMEOUT_MS for connect and send, and by an overall deadline
 * of AKP_TIMEOUT_MS from the start for the reply. */
static int
ask(const struct sockaddr_un *addr, uint8_t kind, const char *client, size_t client_len,
    const char *server, size_t server_len)
{
    unsigned char req[AKP_HEADER_LEN + 2 * AKP_MAX_NAME];
    unsigned char resp[AKP_RESPONSE_LEN];
    size_t req_len, got = 0;
    int64_t deadline = monotonic_ms() + AKP_TIMEOUT_MS;
    int fd, ret = -1, saved;
    ssize_t n;

    memcpy(req, AKP_MAGIC, AKP_MAGIC_LEN);
    req[4] = kind;
    req[5] = (unsigned char)(client_len >> 8);
    req[6] = (unsigned char)(client_len & 0xff);
    req[7] = (unsigned char)(server_len >> 8);
    req[8] = (unsigned char)(server_len & 0xff);
    memcpy(req + AKP_HEADER_LEN, client, client_len);
    memcpy(req + AKP_HEADER_LEN + client_len, server, server_len);
    req_len = AKP_HEADER_LEN + client_len + server_len;

    fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (fd < 0)
        return -1;
    if (set_timeouts(fd) != 0)
        goto out;
    if (connect(fd, (const struct sockaddr *)addr, sizeof(*addr)) != 0)
        goto out;

    n = send(fd, req, req_len, MSG_NOSIGNAL);
    if (n < 0)
        goto out;
    if ((size_t)n != req_len) {
        errno = EMSGSIZE;
        goto out;
    }

    while (got < sizeof(resp)) {
        struct pollfd pfd = { fd, POLLIN, 0 };
        int64_t remaining = deadline - monotonic_ms();
        int rc;

        if (remaining <= 0) {
            errno = ETIMEDOUT;
            goto out;
        }
        rc = poll(&pfd, 1, (int)remaining);
        if (rc < 0 && errno == EINTR)
            continue;
        if (rc < 0)
            goto out;
        if (rc == 0) {
            errno = ETIMEDOUT;
            goto out;
        }
        n = recv(fd, resp + got, sizeof(resp) - got, 0);
        if (n < 0 && errno == EINTR)
            continue;
        if (n < 0)
            goto out;
        if (n == 0) {
            errno = ECONNRESET;
            goto out;
        }
        got += (size_t)n;
    }

    if (memcmp(resp, AKP_MAGIC, AKP_MAGIC_LEN) != 0) {
        errno = EPROTO;
        goto out;
    }
    ret = resp[AKP_MAGIC_LEN];

out:
    saved = errno;
    close(fd);
    errno = saved;
    return ret;
}

/* Map a verdict to the KDC's return code and status. status always points to a string
 * literal: the KDC keeps the pointer after we return. */
static krb5_error_code
verdict_result(int verdict, const char **status)
{
    switch (verdict) {
    case AKP_ALLOW:
        return 0;
    case AKP_CLIENT_NOT_ELIGIBLE:
        *status = "AUTHENTIK_CLIENT_NOT_ELIGIBLE";
        return KRB5KDC_ERR_CLIENT_REVOKED;
    case AKP_SERVICE_DENIED:
        *status = "AUTHENTIK_SERVICE_DENIED";
        return KRB5KDC_ERR_POLICY;
    default:
        *status = "AUTHENTIK_POLICY_UNAVAILABLE";
        return KRB5KDC_ERR_POLICY;
    }
}

static krb5_error_code
check(krb5_context context, krb5_kdcpolicy_moddata moddata, uint8_t kind,
      krb5_const_principal client, krb5_const_principal server, const char **status)
{
    char *cname = NULL, *sname = NULL;
    size_t clen, slen;
    int verdict = AKP_UNAVAILABLE;

    if (moddata == NULL || client == NULL || server == NULL)
        goto done;
    if (krb5_unparse_name(context, client, &cname) != 0)
        goto done;
    if (krb5_unparse_name(context, server, &sname) != 0)
        goto done;
    clen = strlen(cname);
    slen = strlen(sname);
    if (clen == 0 || clen > AKP_MAX_NAME || slen == 0 || slen > AKP_MAX_NAME)
        goto done;

    verdict = ask(&moddata->addr, kind, cname, clen, sname, slen);
    if (verdict < 0) {
        /* Shows up in the KDC's log line for this request, next to the status */
        krb5_set_error_message(context, KRB5KDC_ERR_POLICY,
                               "authentik policy socket %s: %s", moddata->addr.sun_path,
                               strerror(errno));
        verdict = AKP_UNAVAILABLE;
    }

done:
    krb5_free_unparsed_name(context, cname);
    krb5_free_unparsed_name(context, sname);
    return verdict_result(verdict, status);
}

static krb5_error_code
authentik_check_as(krb5_context context, krb5_kdcpolicy_moddata moddata,
                   const krb5_kdc_req *request, const krb5_db_entry *client,
                   const krb5_db_entry *server, const char *const *auth_indicators,
                   const char **status, krb5_deltat *lifetime_out,
                   krb5_deltat *renew_lifetime_out)
{
    (void)request;
    (void)auth_indicators;
    (void)lifetime_out;
    (void)renew_lifetime_out;
    if (client == NULL || server == NULL)
        return verdict_result(AKP_UNAVAILABLE, status);
    return check(context, moddata, AKP_KIND_AS, client->princ, server->princ, status);
}

static krb5_error_code
authentik_check_tgs(krb5_context context, krb5_kdcpolicy_moddata moddata,
                    const krb5_kdc_req *request, const krb5_db_entry *server,
                    const krb5_ticket *ticket, const char *const *auth_indicators,
                    const char **status, krb5_deltat *lifetime_out,
                    krb5_deltat *renew_lifetime_out)
{
    (void)request;
    (void)auth_indicators;
    (void)lifetime_out;
    (void)renew_lifetime_out;
    /* There's no client DB entry for TGS: the client is whoever the presented ticket (the TGT,
     * or for S4U the requesting service's TGT) was issued to. */
    if (server == NULL || ticket == NULL || ticket->enc_part2 == NULL)
        return verdict_result(AKP_UNAVAILABLE, status);
    return check(context, moddata, AKP_KIND_TGS, ticket->enc_part2->client, server->princ,
                 status);
}

static krb5_error_code
authentik_init(krb5_context context, krb5_kdcpolicy_moddata *data_out)
{
    struct krb5_kdcpolicy_moddata_st *data;
    const char *path = getenv(AKP_ENV);
    size_t len;

    *data_out = NULL;
    if (path == NULL || *path == '\0') {
        krb5_set_error_message(context, EINVAL, "%s is not set", AKP_ENV);
        return EINVAL;
    }
    len = strlen(path);
    data = calloc(1, sizeof(*data));
    if (data == NULL)
        return ENOMEM;
    if (len >= sizeof(data->addr.sun_path)) {
        free(data);
        krb5_set_error_message(context, ENAMETOOLONG, "%s is too long", AKP_ENV);
        return ENAMETOOLONG;
    }
    data->addr.sun_family = AF_UNIX;
    memcpy(data->addr.sun_path, path, len + 1);
    *data_out = data;
    return 0;
}

static krb5_error_code
authentik_fini(krb5_context context, krb5_kdcpolicy_moddata moddata)
{
    (void)context;
    free(moddata);
    return 0;
}

AKP_EXPORT krb5_error_code
kdcpolicy_authentik_initvt(krb5_context context, int maj_ver, int min_ver,
                           krb5_plugin_vtable vtable);

krb5_error_code
kdcpolicy_authentik_initvt(krb5_context context, int maj_ver, int min_ver,
                           krb5_plugin_vtable vtable)
{
    krb5_kdcpolicy_vtable vt;

    (void)context;
    (void)min_ver;
    if (maj_ver != 1)
        return KRB5_PLUGIN_VER_NOTSUPP;
    vt = (krb5_kdcpolicy_vtable)vtable;
    vt->name = "authentik";
    vt->init = authentik_init;
    vt->fini = authentik_fini;
    vt->check_as = authentik_check_as;
    vt->check_tgs = authentik_check_tgs;
    return 0;
}
