// SEO helpers: URL normalising and JSON-LD builders. Pure functions, no Astro imports.
import { release, releaseUrl, repo, SITE, type Os } from "./site";



/** "/docs/faq.html" -> "/docs/faq", "/index.html" -> "/". The build emits .html files, but the live URLs are clean. */
export function cleanPath(pathname: string): string {
  const p = pathname.replace(/\.html$/, "").replace(/\/index$/, "").replace(/\/+$/, "");
  return p === "" ? "/" : p;
}

export const canonicalUrl = (pathname: string) => new URL(cleanPath(pathname), SITE).href;

/** Plain text from a small piece of Markdown (links, emphasis, code), for FAQ answers. */
export function plainText(md: string): string {
  return md
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/[*_`]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

/** Question and answer pairs from a Markdown body made of "## Question" sections. */
export function faqFromMarkdown(body: string): { q: string; a: string }[] {
  return body
    .split(/^## /m)
    .slice(1)
    .map((block) => {
      const [q, ...rest] = block.split("\n");
      return { q: plainText(q), a: plainText(rest.join(" ")) };
    })
    .filter((f) => f.q && f.a);
}

export const faqSchema = (faqs: { q: string; a: string }[]) => ({
  "@context": "https://schema.org",
  "@type": "FAQPage",
  mainEntity: faqs.map((f) => ({
    "@type": "Question",
    name: f.q,
    acceptedAnswer: { "@type": "Answer", text: f.a },
  })),
});

export const breadcrumbSchema = (items: { name: string; path: string }[]) => ({
  "@context": "https://schema.org",
  "@type": "BreadcrumbList",
  itemListElement: items.map((it, i) => ({
    "@type": "ListItem",
    position: i + 1,
    name: it.name,
    item: canonicalUrl(it.path),
  })),
});

export const websiteSchema = {
  "@context": "https://schema.org",
  "@type": "WebSite",
  "@id": `${SITE}/#website`,
  name: "Imagory",
  url: `${SITE}/`,
  inLanguage: "en",
  publisher: { "@id": `${SITE}/#project` },
};

export const GITHUB_PROFILE = "https://github.com/Mshahnawaz1";
export const X_PROFILE = "https://x.com/Mshahnawaz0";

export const maintainerSchema = {
  "@context": "https://schema.org",
  "@type": "Person",
  "@id": `${SITE}/about#maintainer`,
  name: "Mohammad Shahnawaz",
  url: GITHUB_PROFILE,
  sameAs: [GITHUB_PROFILE, X_PROFILE],
  jobTitle: "Creator and maintainer of Imagory",
};

export const webPageSchema = (p: { type?: string; title: string; description: string; path: string }) => ({
  "@context": "https://schema.org",
  "@type": p.type ?? "WebPage",
  name: p.title,
  description: p.description,
  url: canonicalUrl(p.path),
  inLanguage: "en",
  isPartOf: { "@id": `${SITE}/#website` },
  about: { "@id": `${SITE}/#app` },
});

export const projectSchema = {
  "@context": "https://schema.org",
  "@type": "Organization",
  "@id": `${SITE}/#project`,
  name: "Imagory",
  url: `${SITE}/`,
  logo: `${SITE}/og.png`,
  sameAs: [repo],
  founder: { "@id": `${SITE}/about#maintainer` },
};

const osName: Record<Os, string> = { windows: "Windows 10, Windows 11", linux: "Linux (x86_64)" };

export const softwareSchema = {
  "@context": "https://schema.org",
  "@type": "SoftwareApplication",
  "@id": `${SITE}/#app`,
  name: "Imagory",
  description:
    "Offline photo organizer for Windows and Linux. Browse local folders and extracted Google Photos exports, review exact duplicates and group faces on your computer with an optional extension.",
  url: `${SITE}/`,
  applicationCategory: "MultimediaApplication",
  operatingSystem: Object.values(osName).join(", "),
  softwareVersion: release.version,
  datePublished: release.date,
  license: `https://spdx.org/licenses/${release.licence}.html`,
  isAccessibleForFree: true,
  offers: { "@type": "Offer", price: "0", priceCurrency: "USD" },
  downloadUrl: releaseUrl,
  image: `${SITE}/og.png`,
  codeRepository: repo,
  sameAs: [repo],
  featureList: [
    "Browse local photo folders and Google Takeout exports in one grid",
    "Fully offline: no telemetry, no account, no update checks",
    "Save edited copies and restore files moved to Imagory Trash",
    "Reads dates, places and people from Takeout JSON",
    "Shows exact duplicates once",
    "Makes a tidy, deduplicated copy of a Takeout export",
    "Combines several Google Takeout exports, for example from more than one account, into one library",
  ],
  publisher: { "@id": `${SITE}/#project` },
  author: { "@id": `${SITE}/about#maintainer` },
};

export const articleSchema = (a: { title: string; description: string; path: string }) => ({
  "@context": "https://schema.org",
  "@type": "TechArticle",
  headline: a.title,
  description: a.description,
  url: canonicalUrl(a.path),
  mainEntityOfPage: canonicalUrl(a.path),
  inLanguage: "en",
  isPartOf: { "@id": `${SITE}/#website` },
  publisher: { "@id": `${SITE}/#project` },
  about: { "@id": `${SITE}/#app` },
});
