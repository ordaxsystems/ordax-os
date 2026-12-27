# Surface artwork provenance

Owner: `ordaxsystems/ordax-os`, Surface visual identity. Policy: `docs/DESKTOP-IDENTITY.md`.

`ordax-symbol.png` is the exact transparent RGBA image supplied and approved by the user on 2026-10-09. SHA-256: `4720934dbb15c8e615e585c8e96f7498f8558a90467b63e150d45af7a5005fb9`; dimensions: 1254 × 1254. It replaces the earlier simplified vector. This file is the single symbol source for Surface, boot and the generated public account/Web bundle. Normal presentation retains the supplied colors; high-contrast presentation uses the same image's alpha as a silhouette. No alternative symbol, runtime generator or remote asset is required. User approval does not assert trademark clearance; artwork/IP review remains a release responsibility.

Runtime derivative (2026-12-26): `ordax-symbol-256.png` is the same approved artwork resampled to 256 × 256 for Surface presentation (the largest display size is 48 CSS px). It is generated from the canonical PNG above, which remains the single symbol source, byte-identical; `symbol.css` references the derivative so the boot path does not decode the full-size image. Derivative SHA-256: `0de1a6625612aea0324d7fd3bad05ca550a3f789d49d53cbdce8990dabe7680a`.

`site/assets/brand/ordax-landscape.png` was generated on 2026-10-09 with OpenAI's built-in image generation tool for this product refresh. SHA-256: `805969ce2fb30001842a545c2dead4516285bcc4973a8673f66aa3599d2601ce`. The public site uses the artwork in social previews. There are no runtime generator dependencies, remote URLs or embedded interface elements. The supplied user-approved brand board informs art direction only. Human artwork/IP review remains a release responsibility.

Generation brief: premium original 16:9 midnight alpine landscape; sculptural navy mountain peaks in the lower third, glacial valley, a thin luminous electric-blue elliptical arc behind the mountains, restrained violet/cyan atmosphere, sparse stars and quiet areas for interface overlays. No text, logo, interface, frames, devices, watermarks, cities or planets.

The tracked PNG is byte-identical to the original. The public site packages it
at `/assets/ordax-landscape.png`. The Surface uses `meridian-field.svg` for
its active field artwork.

Symbol presentation is centralized in `symbol.css`. Native/Web compositions
load this owner directly, and the public site compiles the same rules into its
existing design-system export. Header geometry remains page-owned; alternate
CSS drawings of the symbol have been removed from the public source.
