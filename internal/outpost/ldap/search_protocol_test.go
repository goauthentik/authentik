package ldap

import (
	"fmt"
	"net"
	"testing"
	"time"

	"beryju.io/ldap"
	goldap "github.com/go-ldap/ldap/v3"
	log "github.com/sirupsen/logrus"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
	"goauthentik.io/internal/outpost/ldap/flags"
	"goauthentik.io/internal/outpost/ldap/search/memory"
	api "goauthentik.io/packages/client-go"
)

// acceptAllBinder lets the protocol tests use arbitrary bind DNs. The searcher
// under test still requires flags for the bound DN to be present.
type acceptAllBinder struct{}

func (acceptAllBinder) Bind(req ldap.BindRequest, conn net.Conn) (ldap.LDAPResultCode, error) {
	return ldap.LDAPResultSuccess, nil
}

// startTestLDAPServer runs the real LDAP server (including EnforceLDAP filter
// application) on a loopback port.
func startTestLDAPServer(t *testing.T, searcher ldap.Searcher) string {
	t.Helper()

	server := ldap.NewServer()
	server.EnforceLDAP = true
	server.BindFunc("", acceptAllBinder{})
	server.SearchFunc("", searcher)

	listener, err := net.Listen("tcp", "127.0.0.1:0")
	require.NoError(t, err)

	done := make(chan error, 1)
	go func() {
		done <- server.Serve(listener)
	}()

	t.Cleanup(func() {
		close(server.Quit)
		select {
		case err := <-done:
			assert.NoError(t, err)
		case <-time.After(5 * time.Second):
			t.Error("timed out waiting for the LDAP server to stop")
		}
	})

	return listener.Addr().String()
}

// TestLDAPProtocolObjectClassFilters exercises RFC 4511 search filters over the
// LDAP wire protocol. It covers the OR-of-objectClasses regression from #7835
// and #17956, and validates that the server-side filter application still
// rejects non-matching entries.
func TestLDAPProtocolObjectClassFilters(t *testing.T) {
	groupX := memPartialGroup(memTestGroupXPk, 10, "x")

	dir := &memDirectory{}
	dir.set(
		[]api.User{memAliceUser([]api.PartialGroup{groupX})},
		[]api.Group{
			memGroup(memTestGroupXPk, 10, "x", []api.PartialUser{memAlicePartial()}),
		},
	)

	client, closeAPIServer := memNewAPIClient(t, dir)
	defer closeAPIServer()

	pi := memProviderInstance(client)
	pi.SetFlags(memTestAliceDN, &flags.UserFlags{UserPk: 1, CanSearch: true})
	pi.searcher = memory.NewMemorySearcher(pi, nil)
	pi.s.providers = []*ProviderInstance{pi}
	pi.s.log = log.WithField("logger", "authentik.outpost.ldap.protocol-test")

	addr := startTestLDAPServer(t, pi.s)

	conn, err := goldap.DialURL(fmt.Sprintf("ldap://%s", addr))
	require.NoError(t, err)
	defer func() {
		_ = conn.Close()
	}()
	require.NoError(t, conn.Bind(memTestAliceDN, "password"))

	userDN := pi.GetUserDN("alice")
	groupDN := pi.GetGroupDN("x")

	tests := []struct {
		name   string
		filter string
		want   []string
		absent []string
		empty  bool
	}{
		{
			name:   "OR with group class first",
			filter: "(|(objectClass=posixGroup)(objectClass=posixAccount))",
			want:   []string{userDN, groupDN},
		},
		{
			name:   "OR with account class first",
			filter: "(|(objectClass=posixAccount)(objectClass=posixGroup))",
			want:   []string{userDN, groupDN},
		},
		{
			name:   "nested OR with attributes",
			filter: "(|(&(objectClass=user)(cn=alice))(&(objectClass=group)(cn=x)))",
			want:   []string{userDN, groupDN},
		},
		{
			name:   "conflicting object classes match nothing",
			filter: "(&(objectClass=user)(objectClass=group))",
			empty:  true,
		},
		{
			name:   "NOT excludes users",
			filter: "(!(objectClass=posixAccount))",
			absent: []string{userDN},
		},
		{
			name:   "single group class",
			filter: "(objectClass=posixGroup)",
			want:   []string{groupDN},
			absent: []string{userDN},
		},
	}

	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			res, err := conn.Search(goldap.NewSearchRequest(
				memTestBaseDN,
				goldap.ScopeWholeSubtree,
				goldap.NeverDerefAliases,
				0,
				0,
				false,
				tt.filter,
				[]string{"cn"},
				nil,
			))
			require.NoError(t, err)

			dns := make([]string, 0, len(res.Entries))
			for _, entry := range res.Entries {
				dns = append(dns, entry.DN)
			}

			if tt.empty {
				assert.Empty(t, dns)
			}
			for _, want := range tt.want {
				assert.Contains(t, dns, want)
			}
			for _, absent := range tt.absent {
				assert.NotContains(t, dns, absent)
			}
		})
	}
}
