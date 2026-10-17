# Chinese Competition Presentation Validation

Date: 2026-10-17

## Artifacts

- Editable deck: `deliverables/competition/ResearchPilot_参赛展示.pptx` (12 slides)
- Rendered deck: `deliverables/competition/ResearchPilot_参赛展示.pdf` (12 pages, 16:9, 657,551 bytes)
- Contact sheet: `deliverables/validation/presentation-contact-sheet.png` (2016 x 882)

## Checks

- Exported the final PPTX to PDF with LibreOffice Impress 24.2; `pdfinfo` reports 12 pages at 959.981 x 540 pt.
- Rendered all PDF pages to PNG at 110 dpi and assembled the contact sheet. Visually reviewed all 12 slides, then inspected slides 6, 8 and 9 at full-page resolution.
- Chinese text and fonts render consistently. No visible text or image clipping, slide overflow, or layout collisions were found. The workbench and intervention screenshots retain their intended aspect ratios.
- Slide 8 reports both measured training fractions (50% / 100%), matching the two result curves on slide 9.
- Slide 9 values agree with the run snapshot: median + logistic regression falls from 0.9259 at n=66 to 0.8889 at n=133 under 40% missingness (-3.7 pp); the same-condition KNN + logistic regression reference is 0.9407 at n=133.
- Root verification after the generator and test changes: `58 passed`; the 9 presentation tests and Ruff passed.

## SHA-256

- PPTX: `ce008dec61303d30bce39a91fda764ddbcffb5c3050c35b9fd8fc16aed20f9d7`
- PDF: `5a017687ef809961c9e59df1ce8e4efa1bef472e8ba813c4dd9482e3c98c7d85`
- Contact sheet: `df676c3991f20ae4b867349c309da7714f4f788b21f7468d25adb8b6ebbe88b1`
