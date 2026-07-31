from utils.exporter import Exporter

sample_resume = {
    "personal": {
        "first_name": "Mukesh",
        "last_name": "M",
        "email": "mukesh@example.com",
        "mobile": "+91 9876543210",
        "current_location": "Chennai, India",
        "personal_summary": "SDET with 4+ years experience in <strong>Playwright</strong>, <b>Selenium</b>, Python, Java, Docker."
    },
    "experience": [
        {
            "job_title": "QA Automation Engineer",
            "company_name": "Tech Corp",
            "join_date": "2022",
            "end_date": "Present",
            "description": "Architected E2E automation framework using <strong>Playwright</strong>, Selenium, and Java."
        }
    ],
    "skill_categories": [
        {"category_name": "Automation Tools", "skills": "Playwright, Selenium, Appium"}
    ]
}

pdf_bytes = Exporter.render_latex_fallback_pdf("", resume_data=sample_resume)
pdf_text = pdf_bytes.decode("latin-1", errors="ignore")

print("Contains <strong>?", "<strong>" in pdf_text)
print("Contains <b>?", "<b>" in pdf_text)
print("PDF Bytes size:", len(pdf_bytes))
