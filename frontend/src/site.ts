// Single source of truth for release data and site links.
// To ship a release: bump `release`, add src/content/changelog/<version>.md, push.

export const SITE = "https://www.imagory.app";
export const repo = "https://github.com/Mshahnawaz1/imagory";

export const release = {
  version: "1.0.1",
  tag: "v1.0.1", // must match the GitHub release tag
  date: "2026-12-23",
  licence: "GPL-3.0-only",
};

export type Os = "windows" | "linux";

export const downloads: Record<
  Os,
  { label: string; file: string; requirements: string }
> = {
  windows: {
    label: "Windows",
    file: `Imagory-${release.version}.exe`,
    requirements: "Windows 10 and 11, 64-bit",
  },
  linux: {
    label: "Linux",
    file: `Imagory-${release.version}-linux-x86_64.tar.gz`,
    requirements: "x86_64, Ubuntu 22.04 or newer, X11 or XWayland",
  },
};

export const releaseUrl = `${repo}/releases/tag/${release.tag}`;
export const docsStart = "/docs/getting-started";

export const downloadPage = (os?: Os) => os ? `/download#${os}` : "/download";

export const links = {
  releases: `${repo}/releases`,
  issues: `${repo}/issues`,
  newIssue: `${repo}/issues/new`,
  licence: `${repo}/blob/${release.tag}/LICENSE`,
  editDocs: `${repo}/edit/main/frontend/src/content/docs`,
};

export const nav = [
  { label: "Features", href: "/#features" },
  { label: "Docs", href: docsStart },
  { label: "Changelog", href: "/changelog" },
  { label: "Compare", href: "/compare" },
  { label: "About", href: "/about" },
  { label: "GitHub", href: repo },
];

export const footer = [
  {
    title: "Product",
    links: [
      { label: "Download", href: downloadPage() },
      { label: "Features", href: "/#features" },
      { label: "Changelog", href: "/changelog" },
      { label: "Google Photos alternative", href: "/google-photos-alternative" },
      { label: "Compare with other tools", href: "/compare" },
    ],
  },
  {
    title: "Guides",
    links: [
      { label: "Getting started", href: docsStart },
      { label: "Organize photos on your computer", href: "/docs/organize-photos-on-computer" },
      { label: "Takeout cleanup", href: "/docs/takeout-cleanup" },
      { label: "Troubleshooting", href: "/docs/troubleshooting" },
      { label: "FAQ", href: "/docs/faq" },
    ],
  },
  {
    title: "Project",
    links: [
      { label: "About", href: "/about" },
      { label: "Report a bug", href: links.newIssue },
    ],
  },
  {
    title: "Legal",
    links: [
      { label: "Privacy", href: "/privacy" },
      { label: `Licence (${release.licence})`, href: links.licence },
    ],
  },
];
