import { release } from "./site";

// Home page FAQ. Used by the page and by its FAQPage JSON-LD, so both always match.
export const homeFaqs: { q: string; a: string }[] = [
  {
    q: "What should I look for in a program to organize photos on a PC?",
    a: "Start with how you want to find photos again. Year and month folders work if you mostly browse by date. Imagory can bring several folders together in one timeline and lets you browse by date, place, person, or album. It's an offline photo organizer for Windows 10 and 11 (64-bit) and Linux x86_64.",
  },
  {
    q: "Is Imagory a free, open source Google Photos alternative?",
    a: "Yes, for browsing a local photo library. Imagory opens folders and extracted Google Takeout exports on your computer without an account or uploads. It's desktop only and has no phone backup, cloud storage, or device sync. Choose another tool if you need a library that follows you across devices.",
  },
  {
    q: "Can I organize photos offline with Imagory?",
    a: "Yes. The app makes no network connections: no telemetry, no accounts, no update checks. Your photos, the database, the thumbnails and the logs all stay on your computer.",
  },
  {
    q: "Does Imagory change my photos?",
    a: "Browsing reads your folders. Editing saves a new copy. Takeout cleanup writes a separate organized folder. Move to trash moves the selected files after confirmation. Open Trash to restore files with a saved source path.",
  },
  {
    q: "Can I use Imagory as a Google Takeout photo viewer?",
    a: "Yes. Extract the Takeout ZIP files, keep the JSON files alongside the photos, and add the extracted folder as a source. Imagory can display capture dates, locations, and people names when matching JSON metadata is available. Choose Add as is to browse without making a separate copy.",
  },
  {
    q: "Why does Windows warn me about it?",
    a: "Imagory releases are not code-signed, so Windows SmartScreen may say “Windows protected your PC”. Check the release source and compare the file checksum before running it. Some antivirus tools also flag unsigned single-file programs. You can build it yourself from source instead.",
  },
  {
    q: "Where is my library stored?",
    a: "Choose your data folder at first launch. Imagory suggests Documents\\Imagory on Windows and ~/Imagory on Linux. Back up that folder and your source photos separately.",
  },
  {
    q: "Can Imagory organize photos with offline face recognition?",
    a: "Yes. Install the optional face recognition extension from a downloaded file, then choose a source to scan. It groups similar faces on your computer for you to review and name. Imagory can also show people names already present in Google Takeout metadata without the extension.",
  },
  {
    q: "Can I organize a photo library without Docker?",
    a: "Yes. Imagory opens local folders and extracted Google Takeout exports as a desktop app without Docker, a server, or an account. If you're considering alternatives to Immich or PhotoPrism, decide whether you need a library you can reach from other devices. For desktop cataloging with RAW files and batch editing, see digiKam in the comparison chart.",
  },
  {
    q: "Can I merge multiple Google Takeout exports and remove duplicates?",
    a: "Yes. Run Takeout cleanup on each extracted export and choose the same output folder each time. It checks for exact duplicates across the exports, keeps one copy of each unique file, and puts dated photos in year and month folders. The original exports stay in place.",
  },
  {
    q: "Is it free?",
    a: `Yes. Since v1.0.0, Imagory is free and open source under ${release.licence}. Earlier releases retain their MIT licence. There is no account and nothing to buy.`,
  },
];
