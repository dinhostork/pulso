import {
  APACHE_LICENCE,
  INTER_LICENCE,
  LUCIDE_LICENCE,
  NEWSREADER_LICENCE,
  SPACE_GROTESK_LICENCE,
} from "./texts";

export interface LicensedWork {
  name: string;
  use: string;
  licence: string;
  /** The complete text, which starts with or contains the copyright notice. */
  text: string;
  /** Where the same text stays with the files, from the mobile folder. */
  file: string;
}

/** Every font and icon set in the app. A test compares this list with the assets. */
export const LICENSED_WORKS: readonly LicensedWork[] = [
  {
    name: "Newsreader",
    use: "Titles of Stories",
    licence: "SIL Open Font License 1.1",
    text: NEWSREADER_LICENCE,
    file: "assets/fonts/newsreader/OFL.txt",
  },
  {
    name: "Inter",
    use: "Interface and what people write",
    licence: "SIL Open Font License 1.1",
    text: INTER_LICENCE,
    file: "assets/fonts/inter/OFL.txt",
  },
  {
    name: "Space Grotesk",
    use: "The word in the Pulso logo",
    licence: "SIL Open Font License 1.1",
    text: SPACE_GROTESK_LICENCE,
    file: "assets/brand/space-grotesk/OFL.txt",
  },
  {
    name: "Lucide",
    use: "Icons",
    licence: "ISC License, and MIT License for the icons that come from Feather",
    text: LUCIDE_LICENCE,
    file: "assets/icons/lucide/LICENSE",
  },
  {
    // Expo Router ships this font in every Android build, used or not.
    name: "Material Symbols",
    use: "Included by the navigation library",
    licence: "Apache License 2.0",
    text: APACHE_LICENCE,
    file: "node_modules/@expo-google-fonts/material-symbols/LICENSE_FONT",
  },
];
