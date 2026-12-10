/**
 * @type {Promise<import("@docusaurus/types").Config>}
 */
module.exports = import("./docusaurus.config.esm.mjs").then(($) => $.default);
