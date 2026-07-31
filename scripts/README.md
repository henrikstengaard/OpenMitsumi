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