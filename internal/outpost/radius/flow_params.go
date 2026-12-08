package radius

import (
	"net/url"

	"layeh.com/radius"
	"layeh.com/radius/rfc2865"
)

const (
	FlowParamRadius           = "goauthentik.io/outpost/radius"
	FlowParamCallingStationID = FlowParamRadius + "/rfc2865/calling_station_id"
	FlowParamNASIdentifier    = FlowParamRadius + "/rfc2865/nas_identifier"
	FlowParamNASIPAddress     = FlowParamRadius + "/rfc2865/nas_ip_address"
)

// addFlowParams marks the flow as started by the RADIUS outpost and passes
// on the Access-Request attributes that describe the session, so that
// policies can read them. Attributes that are absent or empty are left out.
func addFlowParams(params url.Values, p *radius.Packet) {
	params.Add(FlowParamRadius, "true")
	if v := rfc2865.CallingStationID_GetString(p); v != "" {
		params.Add(FlowParamCallingStationID, v)
	}
	if v := rfc2865.NASIdentifier_GetString(p); v != "" {
		params.Add(FlowParamNASIdentifier, v)
	}
	if v := rfc2865.NASIPAddress_Get(p); v != nil {
		params.Add(FlowParamNASIPAddress, v.String())
	}
}
