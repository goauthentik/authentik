/**
 * @file Every rule module. `no-invalid-boolean-binding` has no module and
 *   `no-invalid-css` runs on CSS documents instead.
 */

import noBooleanInAttributeBinding from "#rules/no-boolean-in-attribute-binding";
import noComplexAttributeBinding from "#rules/no-complex-attribute-binding";
import noExpressionlessPropertyBinding from "#rules/no-expressionless-property-binding";
import noIncompatiblePropertyType from "#rules/no-incompatible-property-type";
import noIncompatibleTypeBinding from "#rules/no-incompatible-type-binding";
import noInvalidAttributeName from "#rules/no-invalid-attribute-name";
import noInvalidDirectiveBinding from "#rules/no-invalid-directive-binding";
import noInvalidTagName from "#rules/no-invalid-tag-name";
import noLegacyAttribute from "#rules/no-legacy-attribute";
import noMissingElementTypeDefinition from "#rules/no-missing-element-type-definition";
import noMissingImport from "#rules/no-missing-import";
import noNoncallableEventBinding from "#rules/no-noncallable-event-binding";
import noNullableAttributeBinding from "#rules/no-nullable-attribute-binding";
import noPropertyVisibilityMismatch from "#rules/no-property-visibility-mismatch";
import noUnclosedTag from "#rules/no-unclosed-tag";
import noUnintendedMixedBinding from "#rules/no-unintended-mixed-binding";
import noUnknownAttribute from "#rules/no-unknown-attribute";
import noUnknownEvent from "#rules/no-unknown-event";
import noUnknownProperty from "#rules/no-unknown-property";
import noUnknownSlot from "#rules/no-unknown-slot";
import noUnknownTagName from "#rules/no-unknown-tag-name";
import type { RuleModule } from "#rules/rule";

export const ALL_RULES: readonly RuleModule[] = [
    noExpressionlessPropertyBinding,
    noUnintendedMixedBinding,
    noUnknownSlot,
    noNoncallableEventBinding,
    noNullableAttributeBinding,
    noComplexAttributeBinding,
    noBooleanInAttributeBinding,
    noInvalidDirectiveBinding,
    noIncompatibleTypeBinding,
    noMissingImport,
    noUnclosedTag,
    noUnknownTagName,
    noUnknownAttribute,
    noUnknownProperty,
    noUnknownEvent,
    noIncompatiblePropertyType,
    noInvalidTagName,
    noInvalidAttributeName,
    noPropertyVisibilityMismatch,
    noLegacyAttribute,
    noMissingElementTypeDefinition,
];
