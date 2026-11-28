"""One-time development helper: generate a public synthetic guideline PDF."""
from reportlab.pdfgen.canvas import Canvas
from pathlib import Path

target = Path(__file__).with_name("example_guidelines.pdf")
canvas=Canvas(str(target),pagesize=(612,792))
canvas.setFont("Helvetica-Bold",17)
canvas.drawString(56,740,"RaterAgent Synthetic Evaluation Guidelines")
canvas.setFont("Helvetica",11)
for i, text in enumerate([
    "Rule 1 - Needs Met: score 5 for a direct and complete answer.",
    "Rule 2 - Needs Met: score 1 for an irrelevant result.",
    "Rule 3 - Page Quality: look for clarity and verifiable support.",
    "Rule 4 - Provide a comment grounded in the observed landing page.",
    "Rule 5 - Do not invent evidence or ignore missing information."
]):
    canvas.drawString(56,698-i*27,text)
canvas.save()
print(target)
