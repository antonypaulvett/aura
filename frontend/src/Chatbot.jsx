import React, { useState } from "react";
import "./Chatbot.css";

export default function Chatbot() {
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState([]);
  const [loading, setLoading] = useState(false);

  async function sendMessage() {
    if (!input.trim()) return;

    const userMsg = { sender: "user", text: input };
    setMessages(prev => [...prev, userMsg]);
    setLoading(true);

    try {
      const res = await fetch("http://localhost:8000/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: input })
      });

      const data = await res.json();

      const botMsg = { sender: "bot", text: data.reply };
      setMessages(prev => [...prev, botMsg]);

      // Optional command
      if (data.command) {
        const cmd = JSON.stringify(data.command, null, 2);
        setMessages(prev => [
          ...prev,
          { sender: "system", text: `Command detected: ${cmd}` }
        ]);
      }

    } catch (err) {
      setMessages(prev => [
        ...prev,
        { sender: "system", text: "Error connecting to backend" }
      ]);
    }

    setInput("");
    setLoading(false);
  }

  function handleKey(e) {
    if (e.key === "Enter") sendMessage();
  }

  return (
    <div className="chatbot-container">
      <h2 className="title">AURA AI Chatbot</h2>

      <div className="messages-box">
        {messages.map((msg, i) => (
          <div key={i} className={`msg ${msg.sender}`}>
            <span>{msg.text}</span>
          </div>
        ))}

        {loading && <div className="msg bot">Thinking...</div>}
      </div>

      <div className="input-box">
        <input
          type="text"
          placeholder="Type your message..."
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={handleKey}
        />
        <button onClick={sendMessage}>Send</button>
      </div>
    </div>
  );
}
