from fastapi import FastAPI, Request, File, UploadFile, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import Optional, List
import os
from pathlib import Path
import json
import base64
from datetime import datetime
import io

from gemini_handler import ask_gemini
from voice_processor import run_command_if_present, speak

# transcription libraries used by /api/transcribe
import speech_recognition as sr
from pydub import AudioSegment
import tempfile

# PDF generation
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_CENTER

# For image analysis - Configure at module level
import google.generativeai as genai
from PIL import Image

# Configure Gemini Vision API at module level
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
VISION_CONFIGURED = False

if GEMINI_API_KEY and GEMINI_API_KEY != "YOUR_API_KEY_HERE":
    try:
        genai.configure(api_key=GEMINI_API_KEY)
        VISION_CONFIGURED = True
        print("✅ Gemini Vision API configured successfully")
    except Exception as e:
        print(f"❌ Failed to configure Gemini Vision: {e}")
        VISION_CONFIGURED = False
else:
    print("⚠️ GEMINI_API_KEY not set - image analysis will be limited")

app = FastAPI()

# CORS - during dev allow localhost frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class Msg(BaseModel):
    text: str
    session_id: Optional[str] = None

# Store reports temporarily (in production, use a database)
reports_storage = {}

@app.get("/")
async def health():
    return {"status": "AURA backend running"}

@app.post("/api/chat")
async def chat(msg: Msg):
    print(f"📨 Received: {msg.text}")
    
    reply_text, command = ask_gemini(msg.text)
    
    print(f"🤖 Reply: {reply_text}")
    print(f"⚙️ Command: {command}")

    cmd_status = None

    try:
        speak(reply_text)
    except Exception as e:
        print(f"⚠️ TTS Error: {e}")

    return {"reply": reply_text, "command": command, "command_executed": cmd_status}

@app.post("/api/execute")
async def execute(request: Request):
    payload = await request.json()
    cmd = payload.get("command")
    
    print(f"⚙️ Executing: {cmd}")
    
    if not cmd:
        return {"error": "missing command"}
    res = run_command_if_present(cmd)
    
    print(f"✅ Result: {res}")
    
    return {"executed": res}

@app.post("/api/transcribe")
async def transcribe(file: UploadFile = File(...)):
    """
    Accept an uploaded audio file (webm/ogg/wav/m4a/mp3), convert to wav and transcribe.
    """
    print(f"🎤 Transcribing: {file.filename}")
    
    try:
        data = await file.read()
        print(f"📦 Received {len(data)} bytes")
        
        if len(data) == 0:
            print("❌ Empty file!")
            return {"error": "empty_file", "detail": "Uploaded file is empty"}
        
        original_ext = os.path.splitext(file.filename)[1].lower() or ".webm"
        
        with tempfile.NamedTemporaryFile(delete=False, suffix=original_ext) as temp_in:
            temp_in.write(data)
            input_path = temp_in.name

        print(f"💾 Saved to: {input_path}")
        
        wav_path = input_path + ".wav"
        
        try:
            print("🔄 Converting to WAV...")
            audio = AudioSegment.from_file(input_path)
            audio = audio.set_frame_rate(16000).set_channels(1)
            audio.export(wav_path, format="wav")
            print(f"✅ Converted: {wav_path}")
            
        except Exception as e:
            print(f"❌ Conversion error: {e}")
            return {"error": "conversion_error", "detail": str(e)}
        finally:
            try:
                os.remove(input_path)
            except Exception:
                pass

        print("🎯 Transcribing...")
        
        recognizer = sr.Recognizer()
        with sr.AudioFile(wav_path) as source:
            recognizer.adjust_for_ambient_noise(source, duration=0.5)
            audio_data = recognizer.record(source)

        try:
            transcript = recognizer.recognize_google(audio_data)
            print(f"✅ Transcript: '{transcript}'")
        except sr.UnknownValueError:
            print("⚠️ Could not understand audio")
            transcript = ""
        except sr.RequestError as e:
            print(f"❌ Google API error: {e}")
            return {"error": "transcription_service_error", "detail": str(e)}
        finally:
            try:
                os.remove(wav_path)
            except Exception:
                pass

        return {"transcript": transcript}
        
    except Exception as e:
        print(f"❌ Transcription failed: {e}")
        import traceback
        traceback.print_exc()
        return {"error": "transcription_failed", "detail": str(e)}

@app.post("/api/chat-file")
async def chat_file(
    messages: str = Form(...),
    files: List[UploadFile] = File(...)
):
    """
    Accept messages JSON string and multiple files via FormData.
    Analyze uploaded files and generate detailed report.
    """
    print(f"📎 Received chat-file request with {len(files)} file(s)")
    
    try:
        # Parse messages
        messages_list = json.loads(messages)
        print(f"💬 Messages history: {len(messages_list)} messages")
        
        # Get last user message
        last_user_message = ""
        for msg in reversed(messages_list):
            if msg.get("sender") == "user":
                last_user_message = msg.get("text", "")
                break
        
        print(f"📝 User message: '{last_user_message}'")
        
        # Process each file
        analyses = []
        
        for file in files:
            print(f"🔍 Processing: {file.filename}")
            file_data = await file.read()
            
            # Analyze image
            if file.content_type and file.content_type.startswith('image/'):
                analysis = await analyze_image(file_data, file.filename, last_user_message)
            else:
                analysis = {
                    "filename": file.filename,
                    "type": "document",
                    "analysis": "Document uploaded. Only image analysis is currently supported.",
                    "summary": f"Uploaded {file.filename}"
                }
            
            analyses.append(analysis)
        
        # Generate report
        report = generate_report(analyses, last_user_message)
        
        # Store report
        report_id = f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        reports_storage[report_id] = report
        
        print(f"✅ Report generated: {report_id}")
        
        return {
            "reply": report["summary"],
            "report_id": report_id,
            "can_download": True
        }
        
    except Exception as e:
        print(f"❌ File analysis failed: {e}")
        import traceback
        traceback.print_exc()
        
        return {
            "reply": "I could not analyze the image. Please try again with a clear photo of a bill or receipt.",
            "error": str(e)
        }

async def analyze_image(image_data: bytes, filename: str, user_message: str) -> dict:
    """Analyze image using Gemini Vision API"""
    
    if not VISION_CONFIGURED:
        return {
            "filename": filename,
            "type": "image",
            "analysis": f"""Image Analysis (Limited Mode)

Document: {filename}

⚠️ Gemini API not configured. To enable AI-powered analysis:
1. Get API key from: https://aistudio.google.com/app/apikey
2. Set environment variable: export GEMINI_API_KEY='your-key-here'
3. Restart the server

Current analysis is limited without API access.""",
            "summary": f"Uploaded {filename} (API not configured)"
        }
    
    try:
        print("🤖 Analyzing with Gemini Vision...")
        
        # Create model instance
        model = genai.GenerativeModel('gemini-1.5-flash')
        
        # Load image
        image = Image.open(io.BytesIO(image_data))
        print(f"🖼️ Image loaded: {image.size}")
        
        # Create detailed prompt
        prompt = f"""Analyze this financial document carefully. The user said: "{user_message}"

Please provide a DETAILED analysis in this EXACT format:

**DOCUMENT TYPE**
[What type of document is this? Bill, receipt, invoice, etc.]

**DATE**
[Transaction date]

**VENDOR/COMPANY**
[Company or store name]

**ITEMS/SERVICES**
List each item with price:
- Item 1: [price]
- Item 2: [price]
(continue for all items)

**AMOUNTS**
Subtotal: [amount]
Tax: [amount]
Total: [amount]

**CATEGORY**
[Primary spending category: Groceries, Utilities, Entertainment, Healthcare, Transportation, etc.]

**KEY OBSERVATIONS**
[Any important notes, due dates, payment methods, or anomalies]

Be specific and extract ALL visible text and numbers. If something is not visible, say "Not visible in image"."""
        
        # Generate content with image
        response = model.generate_content(
            [prompt, image],
            generation_config=genai.types.GenerationConfig(
                temperature=0.4,
                top_p=0.95,
                top_k=40,
                max_output_tokens=2048,
            )
        )
        
        # Check if response was blocked
        if not response or not response.text:
            print("⚠️ Empty response from Gemini Vision")
            raise Exception("Gemini returned empty response")
        
        analysis_text = response.text
        
        print(f"✅ Analysis complete: {len(analysis_text)} characters")
        
        return {
            "filename": filename,
            "type": "image",
            "analysis": analysis_text,
            "summary": f"Analyzed {filename} - AI extracted all details"
        }
        
    except Exception as e:
        print(f"❌ Image analysis error: {type(e).__name__}")
        print(f"📋 Error details: {str(e)}")
        
        error_message = f"""Image Analysis Error

Could not analyze {filename}.

Error Type: {type(e).__name__}
Error: {str(e)}

Troubleshooting:
1. Ensure image is clear and readable
2. Verify GEMINI_API_KEY is set correctly
3. Check API key has Gemini API enabled in Google Cloud Console
4. Ensure image shows a financial document (bill/receipt)

Current API Status: {"Configured" if VISION_CONFIGURED else "Not Configured"}"""
        
        return {
            "filename": filename,
            "type": "image",
            "analysis": error_message,
            "summary": f"Error analyzing {filename}"
        }

def generate_report(analyses: List[dict], user_message: str = "") -> dict:
    """Generate comprehensive report"""
    
    total_files = len(analyses)
    
    # Build summary
    if total_files == 1:
        summary = f"I analyzed your document: {analyses[0]['filename']}\n\n"
    else:
        summary = f"I analyzed {total_files} documents:\n\n"
    
    # Add insights
    for analysis in analyses:
        if analysis.get('summary'):
            summary += f"✓ {analysis['summary']}\n"
    
    summary += "\n📄 Click 'Download PDF Report' below for the complete detailed analysis with all extracted information."
    
    report = {
        "title": "AURA Financial Document Analysis",
        "date": datetime.now().strftime("%B %d, %Y at %I:%M %p"),
        "user_message": user_message,
        "total_files": total_files,
        "summary": summary,
        "analyses": analyses,
        "recommendations": [
            "Review all charges for accuracy",
            "Keep digital copies for tax records",
            "Track spending patterns for budgeting"
        ]
    }
    
    return report

@app.post("/api/download-report/{report_id}")
async def download_report(report_id: str):
    """Generate and download PDF report"""
    print(f"📄 Generating PDF for: {report_id}")
    
    if report_id not in reports_storage:
        return {"error": "report_not_found", "detail": "Report not found or expired"}
    
    report = reports_storage[report_id]
    
    try:
        # Use BytesIO instead of temp file
        buffer = io.BytesIO()
        create_pdf_report(report, buffer)
        buffer.seek(0)
        
        print(f"✅ PDF created: {len(buffer.getvalue())} bytes")
        
        # Save to temp file for FileResponse
        temp_path = f"/tmp/{report_id}.pdf"
        with open(temp_path, 'wb') as f:
            f.write(buffer.getvalue())
        
        return FileResponse(
            temp_path,
            media_type="application/pdf",
            filename=f"AURA_Report_{datetime.now().strftime('%Y%m%d')}.pdf"
        )
        
    except Exception as e:
        print(f"❌ PDF generation failed: {e}")
        import traceback
        traceback.print_exc()
        return {"error": "pdf_generation_failed", "detail": str(e)}

def create_pdf_report(report: dict, buffer):
    """Create PDF report"""
    
    doc = SimpleDocTemplate(buffer, pagesize=letter, topMargin=0.5*inch)
    styles = getSampleStyleSheet()
    story = []
    
    # Custom styles
    title_style = ParagraphStyle(
        'CustomTitle',
        parent=styles['Heading1'],
        fontSize=24,
        textColor=colors.HexColor('#1e3a8a'),
        spaceAfter=20,
        alignment=TA_CENTER
    )
    
    heading_style = ParagraphStyle(
        'CustomHeading',
        parent=styles['Heading2'],
        fontSize=14,
        textColor=colors.HexColor('#3b82f6'),
        spaceAfter=10,
        spaceBefore=15
    )
    
    # Title
    story.append(Paragraph(report['title'], title_style))
    story.append(Paragraph(f"Generated: {report['date']}", styles['Normal']))
    story.append(Spacer(1, 0.3*inch))
    
    # Summary
    story.append(Paragraph("Executive Summary", heading_style))
    summary_clean = report['summary'].replace('\n', '<br/>')
    summary_clean = summary_clean.replace('✓', '* ')
    summary_clean = summary_clean.replace('📄', '')
    story.append(Paragraph(summary_clean, styles['Normal']))
    story.append(Spacer(1, 0.2*inch))
    
    # User Message
    if report.get('user_message'):
        story.append(Paragraph("Your Request", heading_style))
        user_msg_clean = report['user_message'].replace('<', '&lt;').replace('>', '&gt;')
        story.append(Paragraph(f"<i>\"{user_msg_clean}\"</i>", styles['Normal']))
        story.append(Spacer(1, 0.2*inch))
    
    # Detailed Analysis
    story.append(Paragraph("Detailed Analysis", heading_style))
    
    for idx, analysis in enumerate(report['analyses'], 1):
        # File header
        file_header = f"<b>Document {idx}: {analysis['filename']}</b>"
        story.append(Paragraph(file_header, styles['Heading3']))
        story.append(Spacer(1, 0.1*inch))
        
        # Analysis content - Clean special characters
        analysis_text = analysis.get('analysis', 'No analysis available')
        analysis_text = analysis_text.replace('**', '')
        analysis_text = analysis_text.replace('*', '•')
        analysis_text = analysis_text.replace('\n', '<br/>')
        analysis_text = analysis_text.replace('<', '&lt;').replace('>', '&gt;')
        
        story.append(Paragraph(analysis_text, styles['Normal']))
        story.append(Spacer(1, 0.25*inch))
    
    # Recommendations
    story.append(Paragraph("Recommendations", heading_style))
    for i, rec in enumerate(report.get('recommendations', []), 1):
        rec_clean = rec.replace('<', '&lt;').replace('>', '&gt;')
        story.append(Paragraph(f"{i}. {rec_clean}", styles['Normal']))
        story.append(Spacer(1, 0.05*inch))
    
    # Footer
    story.append(Spacer(1, 0.5*inch))
    footer_text = "Generated by AURA - Your AI Money Coach"
    story.append(Paragraph(footer_text, styles['Normal']))
    
    # Build PDF
    doc.build(story)
    print("✅ PDF built successfully")

if __name__ == "__main__":
    import uvicorn
    print("\n" + "="*60)
    print("🚀 Starting AURA Backend Server")
    print("="*60)
    print(f"📍 URL: http://localhost:8000")
    print(f"🔍 Gemini Chat: {'✅ Configured' if os.getenv('GEMINI_API_KEY') else '❌ Not Configured'}")
    print(f"🖼️ Gemini Vision: {'✅ Configured' if VISION_CONFIGURED else '❌ Not Configured'}")
    
    if not os.getenv("GEMINI_API_KEY"):
        print("\n⚠️  WARNING: GEMINI_API_KEY not set!")
        print("📋 To enable AI features:")
        print("   1. Get key: https://aistudio.google.com/app/apikey")
        print("   2. Set env: export GEMINI_API_KEY='your-key-here'")
        print("   3. Restart server")
    
    print("="*60 + "\n")
    
    uvicorn.run(app, host="0.0.0.0", port=8000)