// @ts-check
import { defineConfig } from "astro/config";
import sitemap from "@astrojs/sitemap";
import { release } from "./src/site.ts";

const SITE = "https://imagory.mshahnawaz.me";
// Pages that change with each release. Other pages get no lastmod rather than a made-up one.
const releaseDated = new Set([`${SITE}/`, `${SITE}/changelog`]);

export default defineConfig({
  site: SITE,
  output: "static",
  trailingSlash: "never",
  build: { format: "file" },
  integrations: [
    sitemap({
      // The download pages are noindex, so they must not be in the sitemap.
      filter: (page) => !page.includes("/download/") && !page.endsWith("/404"),
      serialize(item) {
        if (releaseDated.has(item.url)) item.lastmod = new Date(release.date).toISOString();
        return item;
      },
    }),
  ],
});
