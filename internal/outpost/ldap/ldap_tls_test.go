package ldap

import (
	"crypto/tls"
	"testing"

	log "github.com/sirupsen/logrus"
	"github.com/stretchr/testify/assert"
)

func TestGetCertificatesMatchesTLSServerName(t *testing.T) {
	defaultCert := &tls.Certificate{}
	assignedCert := &tls.Certificate{}
	serverName := "authentik.company"
	ls := &LDAPServer{
		log:         log.WithField("logger", "test"),
		defaultCert: defaultCert,
		providers: []*ProviderInstance{
			{},
			{
				tlsServerName: &serverName,
				cert:          assignedCert,
				certUUID:      "cert",
			},
		},
	}

	cert, err := ls.getCertificates(&tls.ClientHelloInfo{ServerName: "authentik.company"})
	assert.NoError(t, err)
	assert.Same(t, assignedCert, cert)

	cert, err = ls.getCertificates(&tls.ClientHelloInfo{ServerName: "other.company"})
	assert.NoError(t, err)
	assert.Same(t, defaultCert, cert)
}
