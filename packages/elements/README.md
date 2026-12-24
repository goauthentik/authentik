# @goauthentik/elements

Standalone Lit web components for authentik. 

This package was developed for the Authentik Front-End WebUI. If you're working on the front-end,
please maintain the hierarchy: `@goauthentik/web` may depend on this package; this package MUST NOT
have any dependencies in `@goauthentik/web`.

We expect it to have a dependency on `@goauthentik/theme`.  It does, but it is incomplete (see the
note below on "CSS Compromises").

## Commands

```bash
pnpm run test
pnpm run storybook
pnpm run build
```

## Adding an element

Element structure. An element consists of the LitElement Typescript logic, the stylesheet that lives
*within* the element's ShadowDOM, and a root stylesheet that must be incorporated into a parent
context of the component (preferably the root context) that populates the CSS Custom Properties that
inform the theme used by the component's CSS: colors, spacing, shadows, timing, etc.

Let's use `ak-divider` as the example:

- ak-divider.ts :: The barrel file meant to be imported by clients that want to consume the
  component as-is. Provides the `customElements.define()` clause, the `interface
  HTMLElementTagNameMap` amendment, and exports all the types, constants, classes and functions
  needed to support the element or invoke it via the builder function (see `Divider.builder.ts`).
- Divider/Divider.component.ts :: The source logic of the component.
- Divider/Divider.styles.ts :: A stylesheet, compiled with Lit's `css`, that provides the styles for
  the component's ShadowDOM.
- Divider/Divider.root.css :: A stylesheet with the *root* CSS to be added to the document's
  stylesheet
- Divider/Divider.builder.ts :: A utility function that builds the component, using it's _default_
  tagname.
- Divider/Divider.stories.ts :: The Storybook demo for the component.
- Divider/Divider.browser.test.ts :: Unit tests for the component.

The component folder may also have:

- Divider/Divider.render.ts :: If the render tree for a component is particularly complex, it may be
  useful to break them out into their own file.  (Divider doesn't have one; this is for example.)
- Other files that support the functionality of the component.  If there are more than a handful,
  consider creating a categorical subfolder in which to store them.  For example, the Tooltip has a
  state machine to control timings for the appearance/disappearance of Tooltips, and that's in its
  own file.

**Note**: For demo purposes, you will have to add the `.root.css` file to `.storybook/preview.js`.

TODO: Figure out how to lint/fix that. 

## CSS compromises

The elements don't yet have all the CSS they need. Each item below names a missing property, and 
where we need to get it from.

### The elements read PatternFly tokens

The `.root.css` files, and a few rules in `StructuredView.styles.ts`, use `--pf-global--*` names.
`@goauthentik/theme` defines most of those as aliases of its own `--ak-global--*` tokens. Where it
doesn't, or where its dark value isn't the one authentik ships, `.storybook/theme-gaps.css` supplies
a copy of the value from `web/src/styles/global/theme/`. Nothing keeps the copy in step with `web`.

| Token (`--pf-global--…`)     | Problem in the theme               |
| ---------------------------- | ---------------------------------- |
| `BorderColor--light-100`     | undefined                          |
| `link--Color`                | undefined                          |
| `BackgroundColor--300`       | undefined (`web` sets it for dark) |
| `BackgroundColor--light-100` | no dark value                      |
| `Color--dark-100`            | no dark value                      |
| `palette--black-900`         | no dark value                      |
| `BorderColor--200`, `--300`  | dark values are swapped            |
| `danger-color--100`          | different dark value               |
| `primary-color--100`         | different dark value               |

TODO: Fix this.

