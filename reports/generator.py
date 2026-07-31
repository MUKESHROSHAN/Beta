import csv
import json
from pathlib import Path
from typing import List, Dict, Any
from loguru import logger
import pandas as pd
from fpdf import FPDF
from jinja2 import Template
from utils.database import JobRepository, engine, Job, Application
from sqlmodel import Session, select

ROOT = Path(__file__).resolve().parent.parent
REPORTS_DIR = ROOT / "reports"
REPORTS_DIR.mkdir(exist_ok=True)

class PDFReport(FPDF):
    def header(self):
        self.set_font('Helvetica', 'B', 15)
        self.cell(0, 10, 'AI Job Apply Automation - Application Report', border=False, new_x="LMARGIN", new_y="NEXT", align='C')
        self.ln(5)
        
    def footer(self):
        self.set_y(-15)
        self.set_font('Helvetica', 'I', 8)
        self.cell(0, 10, f'Page {self.page_no()}', align='C')

class ReportGenerator:
    @staticmethod
    def get_data() -> List[Dict[str, Any]]:
        """Fetch all jobs combined with application status."""
        with Session(engine) as session:
            statement = select(Job)
            jobs = session.exec(statement).all()
            
            report_data = []
            for j in jobs:
                statement_app = select(Application).where(Application.job_id == j.id)
                app = session.exec(statement_app).first()
                
                report_data.append({
                    "id": j.id,
                    "title": j.title,
                    "company": j.company,
                    "platform": j.platform,
                    "experience": j.experience,
                    "salary": j.salary,
                    "location": j.location,
                    "match_score": j.match_score or 0.0,
                    "status": j.status,
                    "applied_at": app.applied_at.strftime("%Y-%m-%d %H:%M:%S") if (app and app.applied_at) else "N/A",
                    "error_message": app.error_message if app else "N/A"
                })
            return report_data

    @classmethod
    def generate_all(cls) -> Dict[str, str]:
        """Generate all reports and return paths."""
        data = cls.get_data()
        if not data:
            logger.warning("No data found to generate reports.")
            return {}
            
        df = pd.DataFrame(data)
        
        # 1. CSV
        csv_path = REPORTS_DIR / "jobs_report.csv"
        df.to_csv(csv_path, index=False)
        
        # 2. Excel
        xlsx_path = REPORTS_DIR / "jobs_report.xlsx"
        df.to_excel(xlsx_path, index=False, sheet_name="Applications")
        
        # 3. JSON
        json_path = REPORTS_DIR / "jobs_report.json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            
        # 4. HTML
        html_path = REPORTS_DIR / "jobs_report.html"
        html_template = """
        <!DOCTYPE html>
        <html>
        <head>
            <title>Job Application Report</title>
            <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
            <style>
                body { padding: 30px; background-color: #f8f9fa; }
                h1 { margin-bottom: 20px; color: #333; }
                .table-container { background: #fff; padding: 20px; border-radius: 8px; box-shadow: 0 0 10px rgba(0,0,0,0.05); }
            </style>
        </head>
        <body>
            <div class="container-fluid">
                <div class="table-container">
                    <h1 class="text-center">AI Job Apply Automation Report</h1>
                    <p class="text-muted text-center">Generated on: {{ date }}</p>
                    <table class="table table-striped table-hover table-bordered">
                        <thead class="table-dark">
                            <tr>
                                <th>ID</th>
                                <th>Title</th>
                                <th>Company</th>
                                <th>Platform</th>
                                <th>Location</th>
                                <th>Match Score</th>
                                <th>Status</th>
                                <th>Applied At</th>
                            </tr>
                        </thead>
                        <tbody>
                            {% for item in items %}
                            <tr>
                                <td>{{ item.id }}</td>
                                <td>{{ item.title }}</td>
                                <td>{{ item.company }}</td>
                                <td>{{ item.platform.upper() }}</td>
                                <td>{{ item.location }}</td>
                                <td>
                                    <span class="badge {% if item.match_score >= 80 %}bg-success{% elif item.match_score >= 60 %}bg-warning{% else %}bg-danger{% endif %}">
                                        {{ item.match_score }}%
                                    </span>
                                </td>
                                <td>
                                    <span class="badge {% if item.status == 'applied' %}bg-success{% elif item.status == 'failed' %}bg-danger{% else %}bg-secondary{% endif %}">
                                        {{ item.status.upper() }}
                                    </span>
                                </td>
                                <td>{{ item.applied_at }}</td>
                            </tr>
                            {% endfor %}
                        </tbody>
                    </table>
                </div>
            </div>
        </body>
        </html>
        """
        template = Template(html_template)
        html_content = template.render(items=data, date=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(html_content)
            
        # 5. PDF
        pdf_path = REPORTS_DIR / "jobs_report.pdf"
        try:
            pdf = PDFReport()
            pdf.add_page()
            pdf.set_font("Helvetica", size=10)
            
            # Simple list report
            for idx, item in enumerate(data):
                pdf.set_font("Helvetica", "B", 10)
                pdf.cell(0, 6, f"{idx+1}. {item['title']} - {item['company']} ({item['platform'].upper()})", new_x="LMARGIN", new_y="NEXT")
                pdf.set_font("Helvetica", "", 9)
                pdf.cell(0, 5, f"Location: {item['location']} | Salary: {item['salary']} | Match Score: {item['match_score']}%", new_x="LMARGIN", new_y="NEXT")
                pdf.cell(0, 5, f"Status: {item['status'].upper()} | Applied At: {item['applied_at']}", new_x="LMARGIN", new_y="NEXT")
                if item['error_message'] and item['error_message'] != "N/A":
                    pdf.cell(0, 5, f"Error: {item['error_message']}", new_x="LMARGIN", new_y="NEXT")
                pdf.ln(3)
                
            pdf.output(str(pdf_path))
        except Exception as e:
            logger.error(f"Failed to generate PDF Report: {e}")
            pdf_path = "PDF Generation Error"
            
        logger.info("Reports in all formats generated successfully.")
        return {
            "csv": str(csv_path),
            "xlsx": str(xlsx_path),
            "json": str(json_path),
            "html": str(html_path),
            "pdf": str(pdf_path)
        }
