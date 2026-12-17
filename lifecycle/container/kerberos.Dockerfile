# syntax=docker/dockerfile:1

# Stage: Build the outpost runtime
FROM ghcr.io/goauthentik/fips-debian:trixie-slim-fips@sha256:cfc75111b4d813804119ade7669af321ecebeeb0a969ad930bdea0ce71d97227 AS builder

ARG TARGETARCH
ARG TARGETVARIANT

ENV PATH="/root/.cargo/bin:$PATH"
SHELL ["/bin/sh", "-o", "pipefail", "-c"]
RUN rm -f /etc/apt/apt.conf.d/docker-clean; echo 'Binary::apt::APT::Keep-Downloaded-Packages "true";' > /etc/apt/apt.conf.d/keep-cache
RUN --mount=type=cache,id=apt-$TARGETARCH$TARGETVARIANT,sharing=locked,target=/var/cache/apt \
    --mount=type=bind,target=rust-toolchain.toml,src=rust-toolchain.toml \
    apt-get update && \
    apt-get install -y --no-install-recommends \
    # Build essentials
    build-essential \
    curl \
    # aws-lc deps
    cmake clang golang && \
    curl https://sh.rustup.rs -sSf | sh -s -- -y --profile minimal --default-toolchain none && \
    rustup install && \
    rustup default "$(sed -n 's/channel = "\(.*\)"/\1/p' rust-toolchain.toml)" && \
    rustc --version && \
    cargo --version
# See https://github.com/aws/aws-lc-rs/issues/569
ENV AWS_LC_FIPS_SYS_CC=clang

RUN --mount=type=bind,target=rust-toolchain.toml,src=rust-toolchain.toml \
    --mount=type=bind,target=Cargo.toml,src=Cargo.toml \
    --mount=type=bind,target=Cargo.lock,src=Cargo.lock \
    --mount=type=bind,target=.cargo/,src=.cargo/ \
    --mount=type=bind,target=src/,src=src/ \
    --mount=type=bind,target=packages/,src=packages/ \
    --mount=type=bind,target=authentik/lib/default.yml,src=authentik/lib/default.yml \
    --mount=type=cache,id=cargo-git-db-$TARGETARCH$TARGETVARIANT,target=/root/.cargo/git/db/ \
    --mount=type=cache,id=cargo-registry-$TARGETARCH$TARGETVARIANT,target=/root/.cargo/registry/ \
    --mount=type=cache,id=rust-target-$TARGETARCH$TARGETVARIANT,target=/build/target/ \
    cargo build --package authentik --no-default-features --features kerberos --locked --release && \
    cp ./target/release/authentik /bin/authentik

# Stage: Build MIT Kerberos
#
# Built from the release tarball rather than taken from Debian, so the version is pinned
# independently of the base image, and k5crypto uses the base image's OpenSSL (the path that can
# run in FIPS mode) instead of krb5's built-in crypto.
FROM ghcr.io/goauthentik/fips-debian:trixie-slim-fips@sha256:cfc75111b4d813804119ade7669af321ecebeeb0a969ad930bdea0ce71d97227 AS krb5-builder

ARG TARGETARCH
ARG TARGETVARIANT
# Bump all four places together when changing the krb5 version: KRB5_SERIES, KRB5_VERSION
# (builder), KRB5_SHA256, and the runtime stage's KRB5_VERSION default, which feeds the
# io.goauthentik.krb5.version label. The tarball is signed by MIT's krb5 release key, Greg
# Hudson <ghudson@mit.edu>, fingerprint C449 3CB7 39F4 A89F 9852 CBC2 0CBA 0857 5F83 72DF,
# which is vendored in krb5-release-key.asc.
ARG KRB5_SERIES=1.22
ARG KRB5_VERSION=1.22.3
ARG KRB5_SHA256=fe90af8441ad9fa9b064b8e53077cefb782a96f8a68276b031dc54af1789ff0b

SHELL ["/bin/sh", "-o", "pipefail", "-c"]
RUN rm -f /etc/apt/apt.conf.d/docker-clean; echo 'Binary::apt::APT::Keep-Downloaded-Packages "true";' > /etc/apt/apt.conf.d/keep-cache
RUN --mount=type=cache,id=apt-$TARGETARCH$TARGETVARIANT,sharing=locked,target=/var/cache/apt \
    apt-get update && \
    apt-get install -y --no-install-recommends \
    bison \
    build-essential \
    ca-certificates \
    curl \
    gpg \
    gpgv \
    libssl-dev \
    pkg-config

WORKDIR /build
RUN --mount=type=bind,target=/build/krb5-release-key.asc,src=lifecycle/container/krb5-release-key.asc \
    curl -fsSLo krb5.tar.gz "https://kerberos.org/dist/krb5/${KRB5_SERIES}/krb5-${KRB5_VERSION}.tar.gz" && \
    curl -fsSLo krb5.tar.gz.asc "https://kerberos.org/dist/krb5/${KRB5_SERIES}/krb5-${KRB5_VERSION}.tar.gz.asc" && \
    echo "${KRB5_SHA256}  krb5.tar.gz" | sha256sum -c - && \
    gpg --dearmor < krb5-release-key.asc > krb5-release-key.gpg && \
    gpgv --keyring ./krb5-release-key.gpg krb5.tar.gz.asc krb5.tar.gz && \
    tar -xzf krb5.tar.gz && \
    cd "krb5-${KRB5_VERSION}/src" && \
    ./configure \
    --prefix=/opt/krb5 \
    --with-crypto-impl=openssl \
    --with-tls-impl=openssl \
    --without-ldap \
    --without-keyutils \
    --without-tcl && \
    make -j"$(nproc)" && \
    make install

# The authentik kdcpolicy plugin, compiled against the headers just installed. It's a separate
# step so that changing the plugin doesn't rebuild krb5. krb5kdc looks up
# kdcpolicy_authentik_initvt in it, and silently skips a module it can't load, so check that
# the symbol is there.
RUN --mount=type=bind,target=/build/kdcpolicy,src=src/outpost/kerberos/kdcpolicy \
    mkdir -p /opt/krb5/lib/krb5/plugins/kdcpolicy && \
    cc -shared -fPIC -O2 -g0 \
    -std=gnu11 -Wall -Wextra -Werror \
    -U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=3 -fstack-protector-strong -fstack-clash-protection \
    -fvisibility=hidden \
    -I/opt/krb5/include \
    -o /opt/krb5/lib/krb5/plugins/kdcpolicy/authentik.so \
    /build/kdcpolicy/authentik.c \
    -L/opt/krb5/lib -Wl,-rpath,/opt/krb5/lib -Wl,-z,relro,-z,now -Wl,-z,defs -lkrb5 && \
    nm -D --defined-only /opt/krb5/lib/krb5/plugins/kdcpolicy/authentik.so | grep -qw kdcpolicy_authentik_initvt && \
    # Only the KDC, local administration and client tools are shipped. No kadmind, kpasswd,
    # kprop or remote admin: administration is kadmin.local inside the container.
    # The headers are removed too, so anything compiled against them (like the plugin above)
    # must be built before this.
    rm -rf /opt/krb5/include /opt/krb5/share /opt/krb5/lib/pkgconfig \
    /opt/krb5/sbin/kadmind /opt/krb5/sbin/kprop /opt/krb5/sbin/kpropd /opt/krb5/sbin/kproplog \
    /opt/krb5/sbin/sserver /opt/krb5/sbin/sim_server /opt/krb5/sbin/gss-server /opt/krb5/sbin/uuserver \
    /opt/krb5/bin/sclient /opt/krb5/bin/sim_client /opt/krb5/bin/gss-client /opt/krb5/bin/uuclient \
    /opt/krb5/bin/ksu /opt/krb5/bin/kpasswd /opt/krb5/bin/kadmin /opt/krb5/bin/compile_et \
    /opt/krb5/bin/krb5-config

# Stage: Run
FROM ghcr.io/goauthentik/fips-debian:trixie-slim-fips@sha256:cfc75111b4d813804119ade7669af321ecebeeb0a969ad930bdea0ce71d97227

ARG VERSION
ARG GIT_BUILD_HASH
ARG KRB5_VERSION=1.22.3
ENV GIT_BUILD_HASH=$GIT_BUILD_HASH

LABEL org.opencontainers.image.authors="Authentik Security Inc." \
    org.opencontainers.image.source="https://github.com/goauthentik/authentik" \
    org.opencontainers.image.description="goauthentik.io Kerberos outpost image, see https://goauthentik.io for more info." \
    org.opencontainers.image.documentation="https://docs.goauthentik.io" \
    org.opencontainers.image.licenses="https://github.com/goauthentik/authentik/blob/main/LICENSE" \
    org.opencontainers.image.revision=${GIT_BUILD_HASH} \
    org.opencontainers.image.title="authentik Kerberos outpost image" \
    org.opencontainers.image.url="https://goauthentik.io" \
    org.opencontainers.image.vendor="Authentik Security Inc." \
    org.opencontainers.image.version=${VERSION} \
    io.goauthentik.krb5.version=${KRB5_VERSION}

RUN apt-get update && \
    apt-get upgrade -y && \
    apt-get clean && \
    rm -rf /tmp/* /var/lib/apt/lists/*

COPY --from=krb5-builder /opt/krb5 /opt/krb5
COPY --from=builder /bin/authentik /

# The krb5 binaries find their libraries in /opt/krb5/lib through their RPATH. Fail the build if
# any of them can't resolve a shared library.
RUN for binary in /opt/krb5/sbin/* /opt/krb5/bin/* /opt/krb5/lib/krb5/plugins/kdcpolicy/authentik.so; do \
    if ldd "$binary" | grep "not found"; then echo "$binary: missing libraries" && exit 1; fi; \
    done

# The outpost user needs a passwd entry: kadmin.local derives its default admin principal
# (authentik/admin@REALM) from the user name.
# /data holds the realm's principal database and master key stash. Create the mount point owned
# by the outpost user with mode 0700 before declaring the volume, so a new named volume inherits
# that ownership and mode.
RUN groupadd --gid 1000 authentik && \
    useradd --uid 1000 --gid 1000 --no-create-home --home-dir /nonexistent \
    --shell /usr/sbin/nologin authentik && \
    mkdir -p /data && \
    chown 1000:1000 /data && \
    chmod 0700 /data
VOLUME /data

HEALTHCHECK --interval=5s --retries=20 --start-period=3s CMD [ "/authentik", "healthcheck", "kerberos" ]

# krb5kdc listens on 8888 (TCP and UDP), published as 88 by the outpost controllers
EXPOSE 8888/tcp 8888/udp 9300

USER 1000

# The outpost renders krb5.conf and kdc.conf here; pointing the variables at them lets
# kadmin.local and kinit run inside the container use the same configuration.
ENV TMPDIR=/dev/shm/ \
    RUST_BACKTRACE=full \
    PATH="/opt/krb5/sbin:/opt/krb5/bin:${PATH}" \
    KRB5_CONFIG=/dev/shm/authentik-kerberos/krb5.conf \
    KRB5_KDC_PROFILE=/dev/shm/authentik-kerberos/kdc.conf

ENTRYPOINT ["/authentik", "kerberos"]
