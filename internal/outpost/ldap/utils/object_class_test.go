package utils

import (
	"testing"

	"beryju.io/ldap"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
	"goauthentik.io/internal/outpost/ldap/constants"
)

func TestIncludeObjectClass(t *testing.T) {
	tests := []struct {
		name     string
		filter   string
		ocs      map[string]bool
		expected bool
	}{
		{
			name:     "user class includes users",
			filter:   "(objectClass=user)",
			ocs:      constants.GetUserOCs(),
			expected: true,
		},
		{
			name:     "user class excludes groups",
			filter:   "(objectClass=user)",
			ocs:      constants.GetGroupOCs(),
			expected: false,
		},
		{
			name:     "group class excludes users",
			filter:   "(objectClass=group)",
			ocs:      constants.GetUserOCs(),
			expected: false,
		},
		{
			name:     "OR includes groups when group is first",
			filter:   "(|(objectClass=posixGroup)(objectClass=posixAccount))",
			ocs:      constants.GetGroupOCs(),
			expected: true,
		},
		{
			name:     "OR includes users when group is first",
			filter:   "(|(objectClass=posixGroup)(objectClass=posixAccount))",
			ocs:      constants.GetUserOCs(),
			expected: true,
		},
		{
			name:     "OR includes groups when account is first",
			filter:   "(|(objectClass=posixAccount)(objectClass=posixGroup))",
			ocs:      constants.GetGroupOCs(),
			expected: true,
		},
		{
			name:     "OR includes users when account is first",
			filter:   "(|(objectClass=posixAccount)(objectClass=posixGroup))",
			ocs:      constants.GetUserOCs(),
			expected: true,
		},
		{
			name:     "nested OR includes groups",
			filter:   "(|(&(objectClass=user)(uid=adm*))(&(objectClass=group)(cn=adm*)))",
			ocs:      constants.GetGroupOCs(),
			expected: true,
		},
		{
			name:     "nested OR includes users",
			filter:   "(|(&(objectClass=user)(uid=adm*))(&(objectClass=group)(cn=adm*)))",
			ocs:      constants.GetUserOCs(),
			expected: true,
		},
		{
			name:     "AND includes users",
			filter:   "(&(objectClass=user)(objectClass=posixAccount))",
			ocs:      constants.GetUserOCs(),
			expected: true,
		},
		{
			name:     "AND excludes groups",
			filter:   "(&(objectClass=user)(objectClass=posixAccount))",
			ocs:      constants.GetGroupOCs(),
			expected: false,
		},
		{
			name:     "conflicting AND excludes users",
			filter:   "(&(objectClass=user)(objectClass=group))",
			ocs:      constants.GetUserOCs(),
			expected: false,
		},
		{
			name:     "conflicting AND excludes groups",
			filter:   "(&(objectClass=user)(objectClass=group))",
			ocs:      constants.GetGroupOCs(),
			expected: false,
		},
		{
			name:     "NOT excludes users",
			filter:   "(!(objectClass=user))",
			ocs:      constants.GetUserOCs(),
			expected: false,
		},
		{
			name:     "NOT includes groups",
			filter:   "(!(objectClass=user))",
			ocs:      constants.GetGroupOCs(),
			expected: true,
		},
		{
			name:     "NOT person includes containers",
			filter:   "(!(objectClass=person))",
			ocs:      constants.GetContainerOCs(),
			expected: true,
		},
		{
			name:     "OR with NOT excludes users",
			filter:   "(|(objectClass=group)(!(objectClass=person)))",
			ocs:      constants.GetUserOCs(),
			expected: false,
		},
		{
			name:     "OR with NOT includes groups",
			filter:   "(|(objectClass=group)(!(objectClass=person)))",
			ocs:      constants.GetGroupOCs(),
			expected: true,
		},
		{
			name:     "OR with NOT includes containers",
			filter:   "(|(objectClass=group)(!(objectClass=person)))",
			ocs:      constants.GetContainerOCs(),
			expected: true,
		},
		{
			name:     "presence includes users",
			filter:   "(objectClass=*)",
			ocs:      constants.GetUserOCs(),
			expected: true,
		},
		{
			name:     "presence includes groups",
			filter:   "(objectClass=*)",
			ocs:      constants.GetGroupOCs(),
			expected: true,
		},
		{
			name:     "unrelated equality includes users",
			filter:   "(cn=foo)",
			ocs:      constants.GetUserOCs(),
			expected: true,
		},
		{
			name:     "unrelated equality includes groups",
			filter:   "(cn=foo)",
			ocs:      constants.GetGroupOCs(),
			expected: true,
		},
		{
			name:     "AND with unrelated equality includes users",
			filter:   "(&(objectClass=user)(cn=foo))",
			ocs:      constants.GetUserOCs(),
			expected: true,
		},
		{
			name:     "AND with unrelated equality excludes groups",
			filter:   "(&(objectClass=user)(cn=foo))",
			ocs:      constants.GetGroupOCs(),
			expected: false,
		},
		{
			name:     "object class matching is case-insensitive",
			filter:   "(OBJECTCLASS=Person)",
			ocs:      constants.GetUserOCs(),
			expected: true,
		},
	}

	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			filter, err := ldap.CompileFilter(tt.filter)
			require.NoError(t, err)
			assert.Equal(t, tt.expected, IncludeObjectClass(filter, tt.ocs))
		})
	}
}

func TestIncludeObjectClassNil(t *testing.T) {
	assert.True(t, IncludeObjectClass(nil, constants.GetGroupOCs()))
}

func TestFilterReferencesObjectClass(t *testing.T) {
	filter, err := ldap.CompileFilter("(|(objectClass=posixAccount)(objectClass=subschema))")
	require.NoError(t, err)
	assert.True(t, FilterReferencesObjectClass(filter, constants.OCSubSchema))
	assert.True(t, FilterReferencesObjectClass(filter, "POSIXACCOUNT"))
	assert.False(t, FilterReferencesObjectClass(filter, "group"))
	assert.False(t, FilterReferencesObjectClass(nil, "group"))
}
