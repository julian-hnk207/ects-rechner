import io
import os
import sqlite3
import sys
from flask import Flask, jsonify, request, Response, render_template

# 1. App-Konfiguration für den späteren App/EXE-Export
if getattr(sys, 'frozen', False):
    template_folder = os.path.join(sys._MEIPASS, 'templates')
else:
    template_folder = 'templates'

app = Flask(__name__, template_folder=template_folder)
DB_FILE = 'ects.db'

# ReportLab Imports für den PDF-Export (Stelle sicher, dass reportlab installiert ist)
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

# 2. Datenbank-Initialisierung beim Start
def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('''
              CREATE TABLE IF NOT EXISTS grades (
                                                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                                                    name TEXT NOT NULL,
                                                    grade REAL NOT NULL,
                                                    ects REAL NOT NULL,
                                                    semester INTEGER NOT NULL,
                                                    counted INTEGER DEFAULT 1
              )
              ''')
    conn.commit()
    conn.close()

init_db()

# 3. Routen für die Benutzeroberfläche und API
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/grades', methods=['GET'])
def get_grades():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT id, name, grade, ects, semester, counted FROM grades ORDER BY semester ASC, name ASC")
    rows = c.fetchall()
    conn.close()

    grades_list = []
    total_ects = 0.0
    weighted_sum = 0.0
    ects_for_average = 0.0

    for row in rows:
        g = {"id": row[0], "name": row[1], "grade": row[2], "ects": row[3], "semester": row[4], "counted": row[5]}
        grades_list.append(g)

        # ECTS werden immer für den Fortschritt gezählt
        total_ects += row[3]

        # Gewichtung nur, wenn counted = 1
        if row[5] == 1:
            weighted_sum += row[2] * row[3]
            ects_for_average += row[3]

    average = round(weighted_sum / ects_for_average, 2) if ects_for_average > 0 else 0.0

    return jsonify({
        "grades": grades_list,
        "total_ects": total_ects,
        "average": average
    })

@app.route('/api/grades', methods=['POST'])
def add_grade():
    data = request.get_json()
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("INSERT INTO grades (name, grade, ects, semester, counted) VALUES (?, ?, ?, ?, ?)",
              (data['name'], float(data['grade']), float(data['ects']), int(data['semester']), int(data['counted'])))
    conn.commit()
    conn.close()
    return jsonify({"status": "success"}), 201

@app.route('/api/grades/<int:grade_id>', methods=['DELETE'])
def delete_grade(grade_id):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("DELETE FROM grades WHERE id = ?", (grade_id,))
    conn.commit()
    conn.close()
    return jsonify({"status": "success"})

@app.route('/api/grades/export', methods=['GET'])
def export_csv():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT semester, name, grade, ects, counted FROM grades ORDER BY semester ASC")
    rows = c.fetchall()
    conn.close()

    csv_data = "Semester;Modulname;Note;ECTS;Gewichtet\n"
    for row in rows:
        counted_text = "Ja" if row[4] == 1 else "Nein"
        csv_data += f"{row[0]};{row[1]};{row[2]:.1f};{row[3]};{counted_text}\n"

    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-disposition": "attachment; filename=notenspiegel.csv"}
    )

# 4. Der erweiterte PDF-Export mit deinen neuen Stammdaten
@app.route('/api/grades/pdf-export', methods=['POST'])
def export_pdf():
    data = request.get_json() or {}
    student_name = data.get('name', 'Nicht angegeben')
    matrikelnummer = data.get('matrikelnummer', 'Nicht angegeben')
    uni = data.get('uni', 'Nicht angegeben')
    is_dual = data.get('is_dual', False)
    praxispartner = data.get('praxispartner', '')

    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT name, grade, ects, semester, counted FROM grades ORDER BY semester ASC")
    rows = c.fetchall()

    total_ects = sum(row[2] for row in rows)
    weighted_sum = sum(row[1] * row[2] for row in rows if row[4] == 1)
    ects_for_average = sum(row[2] for row in rows if row[4] == 1)
    average = round(weighted_sum / ects_for_average, 2) if ects_for_average > 0 else 0.0
    conn.close()

    pdf_buffer = io.BytesIO()
    doc = SimpleDocTemplate(pdf_buffer, pagesize=A4, rightMargin=54, leftMargin=54, topMargin=54, bottomMargin=54)
    story = []

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('TitleStyle', parent=styles['Heading1'], fontSize=22, textColor=colors.HexColor('#17a2b8'), spaceAfter=15)
    text_style = ParagraphStyle('TextStyle', parent=styles['Normal'], fontSize=11, leading=15, spaceAfter=6)
    label_style = ParagraphStyle('LabelStyle', parent=styles['Normal'], fontSize=11, leading=15, fontName='Helvetica-Bold')

    story.append(Paragraph("🎓 Offizieller ECTS-Leistungsnachweis", title_style))
    story.append(Spacer(1, 10))

    meta_data = [
        [Paragraph("Student(in):", label_style), Paragraph(student_name, text_style), Paragraph("Universität/HS:", label_style), Paragraph(uni, text_style)],
        [Paragraph("Matrikelnummer:", label_style), Paragraph(matrikelnummer, text_style), Paragraph("Studienform:", label_style), Paragraph("Duales Studium" if is_dual else "Vollzeitstudium", text_style)]
    ]

    if is_dual:
        meta_data.append([Paragraph("Praxispartner:", label_style), Paragraph(praxispartner, text_style), "", ""])

    meta_table = Table(meta_data, colWidths=[100, 140, 100, 140])
    meta_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ('TOPPADDING', (0,0), (-1,-1), 4),
        ('LINEBELOW', (0,-1), (-1,-1), 1, colors.HexColor('#17a2b8')),
    ]))
    story.append(meta_table)
    story.append(Spacer(1, 20))

    story.append(Paragraph(f"<b>Aktueller Notenschnitt (gewichtet):</b> {average:.2f}", text_style))
    story.append(Paragraph(f"<b>Gesamte erreichte ECTS:</b> {total_ects}", text_style))
    story.append(Spacer(1, 15))

    table_data = [['Sem.', 'Modulname', 'Note', 'ECTS', 'Gewertet']]
    for row in rows:
        counted_text = "Ja" if row[4] == 1 else "Nein"
        table_data.append([str(row[3]), row[0], f"{row[1]:.1f}", str(row[2]), counted_text])

    mod_table = Table(table_data, colWidths=[40, 260, 60, 60, 60])
    mod_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#17a2b8')),
        ('TEXTCOLOR', (0,0), (-1,0), colors.white),
        ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
        ('FONTSIZE', (0,0), (-1,0), 11),
        ('BOTTOMPADDING', (0,0), (-1,0), 8),
        ('TOPPADDING', (0,0), (-1,0), 8),
        ('ALIGN', (0,0), (0,-1), 'CENTER'),
        ('ALIGN', (2,0), (-1,-1), 'CENTER'),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#dee2e6')),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#f8f9fa')]),
        ('FONTNAME', (0,1), (-1,-1), 'Helvetica'),
        ('FONTSIZE', (0,1), (-1,-1), 10),
        ('BOTTOMPADDING', (0,1), (-1,-1), 6),
        ('TOPPADDING', (0,1), (-1,-1), 6),
    ]))
    story.append(mod_table)

    doc.build(story)
    pdf_buffer.seek(0)

    return Response(pdf_buffer.getvalue(), mimetype='application/pdf',
                    headers={"Content-Disposition": f"attachment; filename=Leistungsnachweis.pdf"})

# 5. App starten
if __name__ == '__main__':
    # Optional: Automatisches Öffnen des Browsers beim Starten
    import webbrowser
    webbrowser.open("http://127.0.0.1:5000")

    app.run(debug=True, port=5000)