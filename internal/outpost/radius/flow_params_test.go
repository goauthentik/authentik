package radius

import (
	"net"
	"net/url"
	"testing"

	"github.com/stretchr/testify/assert"
	"layeh.com/radius"
	"layeh.com/radius/rfc2865"
)

func testAccessRequest(t *testing.T) *radius.Packet {
	p := radius.New(radius.CodeAccessRequest, []byte("foo"))
	assert.NoError(t, rfc2865.UserName_SetString(p, "akadmin"))
	assert.NoError(t, rfc2865.UserPassword_SetString(p, "secret-password"))
	return p
}

func Test_addFlowParams_attributes(t *testing.T) {
	p := testAccessRequest(t)
	assert.NoError(t, rfc2865.CallingStationID_SetString(p, "198.51.100.7"))
	assert.NoError(t, rfc2865.NASIdentifier_SetString(p, "edge-sw01"))
	assert.NoError(t, rfc2865.NASIPAddress_Set(p, net.ParseIP("192.0.2.1")))

	params := url.Values{}
	addFlowParams(params, p)
	assert.Equal(t, url.Values{
		FlowParamRadius:           {"true"},
		FlowParamCallingStationID: {"198.51.100.7"},
		FlowParamNASIdentifier:    {"edge-sw01"},
		FlowParamNASIPAddress:     {"192.0.2.1"},
	}, params)
}

func Test_addFlowParams_absent(t *testing.T) {
	params := url.Values{}
	addFlowParams(params, testAccessRequest(t))
	assert.Equal(t, url.Values{FlowParamRadius: {"true"}}, params)
}

func Test_addFlowParams_empty(t *testing.T) {
	p := testAccessRequest(t)
	assert.NoError(t, rfc2865.CallingStationID_SetString(p, ""))
	assert.NoError(t, rfc2865.NASIdentifier_SetString(p, ""))

	params := url.Values{}
	addFlowParams(params, p)
	assert.Equal(t, url.Values{FlowParamRadius: {"true"}}, params)
}

func Test_addFlowParams_parsed(t *testing.T) {
	p := testAccessRequest(t)
	assert.NoError(t, rfc2865.CallingStationID_SetString(p, "2001:db8::7"))
	raw, err := p.Encode()
	assert.NoError(t, err)
	parsed, err := radius.Parse(raw, []byte("foo"))
	assert.NoError(t, err)

	params := url.Values{}
	addFlowParams(params, parsed)
	assert.Equal(t, "2001:db8::7", params.Get(FlowParamCallingStationID))
	// Secrets in the request are never passed to the flow.
	for _, values := range params {
		assert.NotContains(t, values, "secret-password")
	}
}
