# Background Asset Credits — 《夏末的星轨邮局》 (*Starlight Post Office at Summer's End*)

All background images in `game/assets/bg/` are `1920x1080` RGB JPEGs prepared for commercial distribution under verified open/native licenses.

> Note: Source photographs derived from Wikimedia Commons are archived under `tools/raw_art/wikimedia_src/` (separate from native `bg_*_raw.png` artwork) and processed reproducibly via `tools/stylize_backgrounds.py` (cropping, edge-preserving gouache smoothing, delicate ink lineart overlay, mood-specific color grading, and luminous halation bloom).

---

## 1. Native / Directly Relit Artwork

| Game Asset | Source | Modifications | License / Provenance |
|---|---|---|---|
| `game/assets/bg/bg_post_office_int_day.jpg` | `tools/raw_art/bg_post_office_int_day_raw.png` | Cover-fit Lanczos resize to `1920x1080` RGB JPEG (q=90). | Native project illustration generated for 《夏末的星轨邮局》. |
| `game/assets/bg/bg_post_office_int_evening.jpg` | `tools/raw_art/bg_post_office_int_day_raw.png` | Geometry-locked sunset relighting via `tools/stylize_backgrounds.py`: window sky/ocean transformed to coral-apricot-gold sunset, backlit curtains, diagonal golden god-rays, intensified sunlit floor patches, interior dusk mahogany grade, brass banker desk lamp switched ON with warm tungsten cone/pool/halo, interior-only dust motes, halation bloom, Lanczos resize to `1920x1080` RGB JPEG (q=90). | Derivative of native project illustration (`bg_post_office_int_day_raw.png`). |

---

## 2. Stylized Wikimedia Commons Source Photographs

All six photographs below passed a strict commercial-safe license filter (`CC0`, `Public Domain`, `CC BY`, or `CC BY-SA`; no NC, ND, fair-use, or unknown licenses).

| Game Asset | Wikimedia File Title | Author | License | Source Page | Modifications |
|---|---|---|---|---|---|
| `game/assets/bg/bg_post_office_ext_day.jpg` | `File:Japan79.jpg` | Galvarez68 | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0) | https://commons.wikimedia.org/wiki/File:Japan79.jpg | Edge-preserving anime gouache smoothing, cerulean sky lift, cool-teal shadow / warm-gold highlight grading, soft warm-umber ink lineart, sunlit halation bloom, painterly texture, Lanczos cover-fit to `1920x1080`. |
| `game/assets/bg/bg_coastal_road_day.jpg` | `File:Coastal road, Zamami.jpg` | Guillaume 1995 | [CC BY-SA 4.0](https://creativecommons.org/wiki/by-sa/4.0) | https://commons.wikimedia.org/wiki/File:Coastal_road,_Zamami.jpg | Cropped (`y: 4%–90%`), edge-preserving gouache smoothing, cerulean sky & emerald-turquoise bay color grade, cloud brightening, coastal haze, warm-umber ink lineart, bloom, Lanczos cover-fit to `1920x1080`. |
| `game/assets/bg/bg_seaside_sunset.jpg` | `File:Castel point light house at sunset.jpg` | HuntaWaerea | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/deed.en) | https://commons.wikimedia.org/wiki/File:Castel_point_light_house_at_sunset.jpg | Edge-preserving gouache smoothing, plum-indigo lifted shadows, coral-amber sunset glow, twilight violet zenith wash, soft ink lineart, bloom, Lanczos cover-fit to `1920x1080`. |
| `game/assets/bg/bg_bakery_cafe.jpg` | `File:Boathouse Ōhori Park The interior of the café Ōhorikōen Chūō-ku Fukuoka 20260609 173802.jpg` | Hirho | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0) | https://commons.wikimedia.org/wiki/File:Boathouse_%C5%8Chori_Park_The_interior_of_the_caf%C3%A9_%C5%8Chorik%C5%8Den_Ch%C5%AB%C5%8D-ku_Fukuoka_20260609_173802.jpg | Cropped people-free & speaker-free (`x: 0%–66.8%, y: 29.5%–79.5%`), two-pass edge-preserving gouache smoothing, warm honey-cedar interior vs. cool blue summer window contrast, diagonal sunbeam, warm-umber ink lineart, bloom, Lanczos cover-fit to `1920x1080`. |
| `game/assets/bg/bg_observatory_night.jpg` | `File:Assy-Turgen Observatory against the backdrop of the center of the Milky Way and the star-forming region around Antares.jpg` | Astrobond | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0) | https://commons.wikimedia.org/wiki/File:Assy-Turgen_Observatory_against_the_backdrop_of_the_center_of_the_Milky_Way_and_the_star-forming_region_around_Antares.jpg | Cropped (`y: 4%–95%`), star-preserving two-pass gouache smoothing, deep sapphire-indigo Milky Way color grade, subtle moonlit hillside grass lift, 3 delicate painted Perseid meteor streaks, indigo ink lineart, starlight bloom, Lanczos cover-fit to `1920x1080`. |
| `game/assets/bg/bg_harbor_festival_night.jpg` | `File:Atami Nagahama 20090816.jpg` | Izunosuke | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0) | https://commons.wikimedia.org/wiki/File:Atami_Nagahama_20090816.jpg | Cropped crowd-free (`x: 0%–100%, y: 0%–81.5%`), spark-preserving smoothing, deep indigo-navy sky lift with distant stars in open upper-left sky, composited rippled calm bay-water reflection along the bottom 24%, jewel-toned fireworks vibrancy, dual-radius amber/rose-gold halation bloom, Lanczos resize to `1920x1080`. |

### Attribution & ShareAlike Notice
- Assets based on `CC BY 3.0` / `CC BY 4.0` works must retain author credit, source page link, license link, and indication of modifications (listed above).
- Stylized derivative images based on `CC BY-SA 4.0` works (`bg_post_office_ext_day.jpg`, `bg_coastal_road_day.jpg`, `bg_observatory_night.jpg`) are individually distributed under **CC BY-SA 4.0** (`https://creativecommons.org/licenses/by-sa/4.0`); when distributing the finished game, include this file alongside any credits screen.
- `bg_seaside_sunset.jpg` is derived from a `CC0` public domain dedication photograph (credit given voluntarily).
