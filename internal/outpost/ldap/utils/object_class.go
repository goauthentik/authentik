package utils

import (
	"strings"

	"beryju.io/ldap"
	ber "github.com/nmcclain/asn1-ber"
	"goauthentik.io/internal/outpost/ldap/constants"
)

// IncludeObjectClass reports whether filter could match an entry with the given
// object classes. Non-objectClass predicates are unknown; false means the entry
// type can be skipped, true or unknown means it must be generated. The LDAP
// server applies the complete filter afterwards.
func IncludeObjectClass(filter *ber.Packet, objectClasses map[string]bool) bool {
	if filter == nil {
		return true
	}
	return evaluateObjectClassFilter(filter, objectClasses) != filterMatchFalse
}

// FilterReferencesObjectClass reports whether filter contains an objectClass
// equality assertion for objectClass.
func FilterReferencesObjectClass(filter *ber.Packet, objectClass string) bool {
	if filter == nil {
		return false
	}
	return filterReferencesObjectClass(filter, objectClass)
}

type filterMatch int

const (
	// filterMatchUnknown depends on attributes other than objectClass.
	filterMatchUnknown filterMatch = iota
	filterMatchTrue
	filterMatchFalse
)

func evaluateObjectClassFilter(f *ber.Packet, objectClasses map[string]bool) filterMatch {
	switch f.Tag {
	case ldap.FilterAnd:
		match := filterMatchTrue
		for _, child := range f.Children {
			switch evaluateObjectClassFilter(child, objectClasses) {
			case filterMatchFalse:
				return filterMatchFalse
			case filterMatchUnknown:
				match = filterMatchUnknown
			}
		}
		return match
	case ldap.FilterOr:
		match := filterMatchFalse
		for _, child := range f.Children {
			switch evaluateObjectClassFilter(child, objectClasses) {
			case filterMatchTrue:
				return filterMatchTrue
			case filterMatchUnknown:
				match = filterMatchUnknown
			}
		}
		return match
	case ldap.FilterNot:
		if len(f.Children) != 1 {
			return filterMatchUnknown
		}
		switch evaluateObjectClassFilter(f.Children[0], objectClasses) {
		case filterMatchTrue:
			return filterMatchFalse
		case filterMatchFalse:
			return filterMatchTrue
		default:
			return filterMatchUnknown
		}
	case ldap.FilterEqualityMatch:
		if len(f.Children) != 2 {
			return filterMatchUnknown
		}
		if !isObjectClassAttribute(f.Children[0].Value) {
			return filterMatchUnknown
		}
		value, ok := f.Children[1].Value.(string)
		if !ok {
			return filterMatchUnknown
		}
		if hasObjectClass(objectClasses, value) {
			return filterMatchTrue
		}
		return filterMatchFalse
	case ldap.FilterPresent:
		if f.Data != nil && strings.EqualFold(f.Data.String(), constants.OC) {
			return filterMatchTrue
		}
		return filterMatchUnknown
	default:
		return filterMatchUnknown
	}
}

func filterReferencesObjectClass(f *ber.Packet, objectClass string) bool {
	if f.Tag == ldap.FilterEqualityMatch && len(f.Children) == 2 && isObjectClassAttribute(f.Children[0].Value) {
		if value, ok := f.Children[1].Value.(string); ok && strings.EqualFold(value, objectClass) {
			return true
		}
	}
	for _, child := range f.Children {
		if filterReferencesObjectClass(child, objectClass) {
			return true
		}
	}
	return false
}

func isObjectClassAttribute(value any) bool {
	attribute, ok := value.(string)
	return ok && strings.EqualFold(attribute, constants.OC)
}

func hasObjectClass(objectClasses map[string]bool, objectClass string) bool {
	for name, included := range objectClasses {
		if strings.EqualFold(name, objectClass) {
			return included
		}
	}
	return false
}
