# Lit Analyzer for VS Code

Type-checks [Lit](https://lit.dev) templates in VS Code, using `@goauthentik/lit-analyzer` on the TypeScript 7 language server. It reports problems such as unknown elements, attributes and properties, incompatible binding types and invalid CSS, and offers quick fixes for many of them.

## Features

- **Diagnostics** for Lit templates and component definitions, with quick fixes.
- **Completions** in `html` templates for tag names, closing tags, attributes, `.property`, `?boolean` and `@event` bindings, and attribute values from string literal union types and parent slot names. In `css` templates: CSS properties and values, custom properties declared by components, and `::part()` names.
- **Hover** for tags, attributes, properties, events, slot names, CSS parts and CSS custom properties.
- **Go to definition** from a tag, attribute, property or event binding, or a CSS custom property, to the component's declaration.
- **Rename** of custom element tag names across all templates and the `customElements.define` call.
- **Folding** of elements that span several lines.

Inside a template, lit completions replace the TypeScript list: TypeScript only offers globals there, which do not apply to HTML or CSS. Inside a `${...}` expression the TypeScript results are left alone. Formatting of templates and automatic closing-tag insertion are not available.

It replaces `ts-lit-plugin` and the `lit-plugin` extension. Those ran as tsserver plugins, and TypeScript 7 has no tsserver plugins. This extension adds its results to the TypeScript 7 language server's responses instead.

## Requirements

- One of these TypeScript extensions, running TypeScript 7.1 or later:
    - `typescriptteam.vscode-typescript`
    - `typescriptteam.vscode-typescript-nightly`
    - `typescriptteam.native-preview`
- The native language server turned on (`js/ts.experimental.useTsgo`).

If none of these is installed, or the server runs an older version, the extension writes a message to the **Lit Analyzer** output channel and does nothing else.

## Try it locally

```sh
cd packages/vscode-lit-plugin
pnpm build
code --extensionDevelopmentPath="$PWD" ../../web
```

You can also open `packages/vscode-lit-plugin` in VS Code and press F5. Run `pnpm build` first.

Lit diagnostics appear in the Problems panel with the source `lit-plugin` and the rule id as their code.

## Configuration

The extension reads the same options as `ts-lit-plugin` from the project's `tsconfig.json`:

```json
{
    "compilerOptions": {
        "plugins": [
            { "name": "ts-lit-plugin", "strict": true, "rules": { "no-unknown-tag-name": "off" } }
        ]
    }
}
```

The plugin name `@goauthentik/lit-analyzer` also works.

VS Code settings override the tsconfig options. Rules are merged one by one, so a setting for one rule leaves the others as they are. Only settings you set yourself are applied.

| Setting                               | Description                                                                            |
| ------------------------------------- | -------------------------------------------------------------------------------------- |
| `lit-plugin.disable`                  | Turn off all lit diagnostics and quick fixes.                                          |
| `lit-plugin.strict`                   | Use the strict rule defaults.                                                          |
| `lit-plugin.rules.<rule>`             | `default`, `off`, `warning` or `error` for one rule.                                   |
| `lit-plugin.htmlTemplateTags`         | Template tags that contain HTML. Default: `html`, `raw`.                               |
| `lit-plugin.cssTemplateTags`          | Template tags that contain CSS. Default: `css`.                                        |
| `lit-plugin.globalTags`               | Element names that always exist.                                                       |
| `lit-plugin.globalAttributes`         | Attribute names that always exist.                                                     |
| `lit-plugin.globalEvents`             | Event names that always exist.                                                         |
| `lit-plugin.customHtmlData`           | Extra elements and attributes in the VS Code HTML custom data format.                  |
| `lit-plugin.maxProjectImportDepth`    | How many imports deep to look for element definitions in the project. `-1`: no limit.  |
| `lit-plugin.maxNodeModuleImportDepth` | How many imports deep to look for element definitions in npm packages. `-1`: no limit. |
| `lit-plugin.securitySystem`           | `off` or `ClosureSafeTypes`.                                                           |
| `lit-plugin.dontShowSuggestions`      | Leave fix suggestions out of diagnostic messages.                                      |

A changed setting takes effect the next time the language server asks for a file's diagnostics, usually on the next edit.

## How it works

The extension registers LSP middleware with the TypeScript extension for `textDocument/diagnostic`, `textDocument/codeAction`, `textDocument/completion`, `textDocument/hover`, `textDocument/definition`, `textDocument/prepareRename`, `textDocument/rename` and `textDocument/foldingRange`. A worker thread connects to the language server's API pipe, reads the server's current snapshot, runs the analyzer on the requested file, and returns LSP results. The extension adds them to the server's response, or replaces it inside templates.
