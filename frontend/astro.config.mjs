// @ts-check
import { defineConfig } from "astro/config";
import sitemap from "@astrojs/sitemap";
import { downloadPage, release, SITE } from "./src/site.ts";

// Pages that change with each release. Other pages get no lastmod rather than a made-up one.
const releaseDated = new Set([`${SITE}/`, `${SITE}/changelog`]);

export default defineConfig({
  site: SITE,
  output: "static",
  trailingSlash: "never",
  build: { format: "file" },
  redirects: {
    "/download/windows": downloadPage("windows"),
    "/download/linux": downloadPage("linux"),
  },
  integrations: [
    sitemap({
      // Exclude the noindex download page, redirects, and the 404 page.
      filter(page) {
        const path = new URL(page).pathname;
        return path !== "/docs" && path !== "/404" && !/^\/download(?:\/|$)/.test(path);
      },
      serialize(item) {
        if (releaseDated.has(item.url)) item.lastmod = new Date(release.date).toISOString();
        return item;
      },
    }),
  ],
});
