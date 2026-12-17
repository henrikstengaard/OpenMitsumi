# Scripts

Her er et selvstændigt Python-script, som læser arket Punktliste direkte fra Mechanical Master .xlsx-filen og genererer en kontrol-PDF i samme stil som de tidligere PDF’er:

generate_mechanical_master_pdf.py

Det medtager automatisk alle punkter med status:

Fastlagt
Målt
Verificeret

Punkter med Ikke målt eller uden X/Y-koordinater udelades.

PDF’en indeholder:

fuld 1:1-oversigt
10 mm koordinatgitter
huller, tastcentre, datum-, connector-, OUT- og LED-punkter
Reference-ID ved hvert punkt
separate markeringer for målte og verificerede punkter
A4-landskabssider med overlap
100 × 20 mm kalibreringsfelt
komplet auditliste over alle inkluderede punkter
Installation

Scriptet kræver kun ReportLab ud over Python:

pip install reportlab

Det læser .xlsx-filen direkte med Pythons standardbibliotek og kræver derfor ikke Excel, LibreOffice eller openpyxl.

Brug
python generate_mechanical_master_pdf.py \
  OpenMitsumi_Mechanical_Master_Measurements_Rev0.3.xlsx \
  -o OpenMitsumi_Mechanical_Master_Rev0.3_Control.pdf

På Windows kan kommandoen eksempelvis være:

python .\generate_mechanical_master_pdf.py `
  .\OpenMitsumi_Mechanical_Master_Measurements_Rev0.3.xlsx `
  -o .\OpenMitsumi_Mechanical_Master_Rev0.3_Control.pdf

Uden -o bliver PDF’en automatisk gemt ved siden af Excel-filen med _Control.pdf tilføjet til navnet:

python generate_mechanical_master_pdf.py Mechanical_Master.xlsx

giver:

Mechanical_Master_Control.pdf
Valgmuligheder

Skjul Reference-ID’er:

python generate_mechanical_master_pdf.py Mechanical_Master.xlsx --no-labels

Angiv dimensionerne manuelt:

python generate_mechanical_master_pdf.py Mechanical_Master.xlsx \
  --board-width 441 \
  --board-height 135

Brug et andet arknavn:

python generate_mechanical_master_pdf.py Mechanical_Master.xlsx \
  --sheet Punktliste

## Membrane til KiCad

Tre scripts oversætter de rensede membran-PNG'er i
`docs/a500-keyboard-membrane/` til KiCad-projektet i
`hardware/kicad/open-mitsumi/`:

`membrane_vectorizer.py`
: Bibliotek. Klassificerer pixels i kobber, kontaktflader, huller og
  boardkant, udtynder kobberet til centerlinjer (Guo-Hall), retter dem op til
  0/45/90 grader og udleder netlisten direkte fra rasteret.

`generate_open_mitsumi_pcb.py`
: Skriver `open-mitsumi.kicad_pcb`, `.kicad_pro` og `.kicad_sch`.
  `--report` viser kun de udmålte værdier uden at skrive filer.

`verify_open_mitsumi_pcb.py`
: Læser boardet ind igen og kontrollerer mål, ensartede spor- og padstørrelser,
  clearance og at kobberets faktiske forbindelser matcher den erklærede
  netliste. `--preview` gentegner `open-mitsumi-preview.png` (samme pixelgitter
  som membran-PNG'erne, 180 dpi) og `open-mitsumi-preview.pdf` (vektor, 1:1,
  oversigtsside plus A4-fliser med overlap og kalibreringsfelt).

Kræver `numpy`, `opencv-python` og `pillow`; PDF'en kræver desuden `reportlab`:

    pip install numpy opencv-python pillow reportlab

Brug:

    python scripts/generate_open_mitsumi_pcb.py
    python scripts/verify_open_mitsumi_pcb.py --preview

Se `hardware/kicad/open-mitsumi/README.md` for detaljer.

## A1200-matrix og Rev.A-skematik

`kicad_sexpr.py`
: Lille S-expression-læser, som verifikationsscripts deler.

`amiga_keyboard.py`
: Matrixdata: A500-tastmatrixen, A500-halens 31 ben og A1200-halens 2 x 17 ben.

`extract_a1200_matrix.py`
: Udleder A1200-membranens matrix fra `docs/a1200-keyboard-membrane/`,
  navngiver tasterne ved at lægge dem oven på A500-boardet og kontrollerer
  halens benfordeling mod `A1200_TAIL_SIGNALS`. Resultatet er beskrevet i
  `docs/A1200_keyboard_matrix.txt`.

`generate_open_mitsumi_sch.py`
: Skriver Rev.A-skematikken i `hardware/kicad/openmitsumi-reva/`: matrix,
  A1200-hale, ESP32-S3 med USB-C, KCLK/KDAT-interface og kabler. Hver komponent
  har et `Variant`-felt (`ALL`, `A1200`, `CTRL`, `A500`, `BIGBOX`), der vælger
  den model, den monteres i.

`verify_open_mitsumi_sch.py`
: Læser skematikken ind igen, genopbygger netlisten ud fra benpositioner og
  labels og kontrollerer matrix, A1200-isolation, GPIO-fordeling, 5 V-grænser,
  kabler og hver models monterede net.

Brug:

    python scripts/extract_a1200_matrix.py
    python scripts/generate_open_mitsumi_sch.py
    python scripts/verify_open_mitsumi_sch.py

Se `hardware/kicad/openmitsumi-reva/README.md` for detaljer.
