# @goauthentik/elements

Standalone Lit web components for authentik. `web` depends on this package; this package must not
depend on `web`.

## Commands

Run these from `packages/elements`, after `pnpm install` at the repository root.

```bash
pnpm run test         # Browser tests, in headless Chromium
pnpm run storybook    # Storybook on port 6007
pnpm run build        # Compile to dist/
```

The first test run on a machine may need
`pnpm exec playwright install chromium-headless-shell`. The root and `web/` workspaces have separate
lockfiles, so they can resolve different Playwright versions, each with its own browser build.

## Adding an element

An element keeps its tests (`*.browser.test.ts`) and stories (`*.stories.ts`) beside its source, and
both are picked up by name. If it has a `.root.css` file, add an import for it to
`.storybook/preview.js`.

## CSS compromises

The elements don't yet carry all the CSS they need. Each item below names what stands in for the
missing piece, and what has to happen before the stand-in can go.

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

To resolve it:

1. Add the undefined tokens to `packages/theme/src/authentik/`, and their aliases to
   `packages/theme/src/patternfly/`.
2. For each token whose dark value differs, decide whether the theme or
   `web/src/styles/global/theme/colors-dark.css` is right, and change the other one.
3. Delete `theme-gaps.css` and its import. The stories should look the same.
4. Rewrite the elements to use `--ak-global--*` names, one element at a time, using the alias list in
   `packages/theme/src/patternfly/` as the lookup table.

`Label.root.css` also reads `--pf-global--custom-color--200` and `--300`, which nothing defines, in
`web` or here. Choose real tokens for them in step 4.

### Element defaults live in the document

Each element's `--ak-c-*` defaults are set on `:root` by its `.root.css`, and the shadow styles have
no fallbacks. Every consumer has to load those files, as Storybook does in `.storybook/preview.js` and
`web` does in its `index.global.css` files. The tests run without them, so they check behavior and not
appearance.

To resolve it, move the defaults into each element's `:host` rule, reading an outer token that a
consumer may set. The dark rules in `Label.root.css` and `Progress.root.css` select on
`html[data-theme="dark"]`, so they first need theme tokens that change by themselves in dark mode.

### Fonts and page text come from outside

`ak-label` draws its icons with the Font Awesome face from `@goauthentik/fonts/icons.css`, which must
be loaded in the document because `@font-face` has no effect inside a shadow root. This is a permanent
requirement on consumers.

`.storybook/preview.css` repeats the small part of `web`'s page reset that the stories rely on: font,
text color, background and heading margins. It can go once the theme package ships a base stylesheet.

### The theme is built without type checking

The theme's stylesheet is generated, so `pnpm run storybook` builds it first. The `build:theme` script
passes `--noCheck` because the theme's own `build` currently fails: the type declarations in the
installed `@styleframe/*` packages use extensionless re-exports, which `nodenext` resolution rejects.
Once `pnpm --dir ../theme run build` passes, make `build:theme` call that instead.
