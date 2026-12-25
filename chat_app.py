"""Kuzey Market asistanını yerel Gradio sohbeti olarak çalıştırır."""
import argparse
import sqlite3
from pathlib import Path

from kuzey.assistant import CHAT_HISTORY_MESSAGES, ReportingAssistant
from kuzey.llm import ChatModel, PROVIDERS
from kuzey.safety import redact_emails


def text_history(history):
    """Gradio metin bloklarını asistanın mesaj biçimine dönüştürür."""
    messages = []
    for message in history[-CHAT_HISTORY_MESSAGES:]:
        content = message.get("content")
        if isinstance(content, list):
            content = "\n".join(
                block["text"] for block in content
                if isinstance(block, dict) and block.get("type") == "text"
                and isinstance(block.get("text"), str)
            )
        if message.get("role") in {"user", "assistant"} and isinstance(content, str):
            messages.append({"role": message["role"], "content": content})
    return messages


def create_app(assistant):
    import gradio as gr

    def reply(message, history):
        question = redact_emails(message.strip())
        if not question:
            return "Bir rapor sorusu yaz."
        return assistant.ask(question, history=text_history(history))["answer"]

    return gr.ChatInterface(
        fn=reply,
        title="Kuzey Market",
        description="Satış, sipariş ve iadeler hakkında soru sor. Yanıtı takip eden sorularda sohbetin bağlamı korunur.",
        chatbot=gr.Chatbot(label="Sohbet", height=520),
        textbox=gr.Textbox(
            placeholder="Örneğin, mart ayında kaç sipariş verildi?",
            max_lines=4,
            submit_btn="Gönder",
        ),
        examples=[
            "Mart 2025'te kaç sipariş verildi?",
            "2025 yılında aylara göre ciro nasıl dağıldı?",
            "En iyi ürünümüz hangisi?",
        ],
        examples_label="Örnek sorular",
        run_examples_on_click=False,
        cache_examples=False,
        save_history=False,
        flagging_mode="never",
        analytics_enabled=False,
        api_visibility="private",
    )


def main():
    parser = argparse.ArgumentParser(description="Kuzey Market sohbet arayüzü")
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--provider", choices=PROVIDERS)
    parser.add_argument("--port", type=int, default=7860)
    args = parser.parse_args()
    try:
        assistant = ReportingAssistant(args.db, ChatModel(args.provider))
        demo = create_app(assistant)
    except ModuleNotFoundError as exc:
        if exc.name != "gradio":
            raise
        parser.exit(1, "Sohbet arayüzü için requirements-ui.txt bağımlılıklarını kurun.\n")
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"Arayüz başlatılamadı ({type(exc).__name__}). Ayarları ve veritabanı yolunu kontrol edin.\n")
    demo.launch(
        server_name="127.0.0.1", server_port=args.port, share=False,
        footer_links=[], run_history=False,
    )


if __name__ == "__main__":
    main()
