package ak

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"net/url"
	"sync/atomic"
	"testing"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
	api "goauthentik.io/packages/client-go"
)

// Something other than authentik on AUTHENTIK_HOST can answer 200 with an empty body
func TestNewAPIController_EmptyResponse(t *testing.T) {
	outpost := api.NewOutpost(
		"8d68ac38-bbcf-4beb-a6c9-ad04b2fb1c4a", "ldap", api.OUTPOSTTYPEENUM_LDAP,
		[]int32{}, []api.Provider{}, api.NullableServiceConnection{}, 60, "ldap", map[string]any{},
	)
	outposts := api.NewPaginatedOutpostList(
		*api.NewPagination(0, 0, 1, 1, 1, 1, 1), []api.Outpost{*outpost}, map[string]any{},
	)
	var calls atomic.Int32
	mux := http.NewServeMux()
	mux.HandleFunc("GET /api/v3/outposts/instances/", func(w http.ResponseWriter, r *http.Request) {
		if calls.Add(1) > 1 {
			w.Header().Set("Content-Type", "application/json")
			assert.NoError(t, json.NewEncoder(w).Encode(outposts))
		}
	})
	mux.HandleFunc("GET /api/v3/root/config/", func(w http.ResponseWriter, r *http.Request) {})
	srv := httptest.NewServer(mux)
	defer srv.Close()
	akURL, err := url.Parse(srv.URL)
	require.NoError(t, err)

	assert.Nil(t, NewAPIController(*akURL, "a-token"))
	assert.Equal(t, int32(2), calls.Load())
}
