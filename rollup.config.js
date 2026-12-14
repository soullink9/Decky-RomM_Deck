// Bundles src/ into dist/index.js, the ES module Decky Loader imports, with Decky's own Rollup preset
// (the one the plugin template and the Decky store's build use). It leaves React and @decky/ui out of the
// bundle: Decky Loader provides them at runtime (as the SP_REACT and DFL globals).
import deckyPlugin from "@decky/rollup";

export default deckyPlugin({
  // Add your extra Rollup options here
});
