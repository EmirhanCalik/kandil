const js = require("@eslint/js");
const globals = require("globals");

module.exports = [
  { ignores: ["web/vendor/**", "node_modules/**", "test-results/**", "playwright-report/**"] },
  js.configs.recommended,
  { files: ["web/**/*.js"], languageOptions: { sourceType: "module", globals: globals.browser } },
  { files: ["tools/*.mjs", "e2e/*.mjs", "*.mjs"], languageOptions: { sourceType: "module", globals: { ...globals.node, ...globals.browser } } },
  { files: ["eslint.config.js"], languageOptions: { sourceType: "commonjs", globals: globals.node } },
];
