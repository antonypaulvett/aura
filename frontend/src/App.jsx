import React, { useState, useRef, useEffect } from "react";
import "./App.css";

function App() {
  const [messages, setMessages] = useState(() => {
    const saved = localStorage.getItem("aura-chat-history");
    return saved
      ? JSON.parse(saved)
      : [
          {
            id: 1,
            sender: "ai",
            text: "Hi, I'm Aura – your AI money coach. You can upload bills or ask me anything about your money.",
          },
        ];
  });

  /* ===================== GOALS STATES ===================== */
  const [goals, setGoals] = useState(() => {
    const saved = localStorage.getItem("aura-goals");
    return saved ? JSON.parse(saved) : [];
  });
  const [showGoalsPanel, setShowGoalsPanel] = useState(false);
  const [newGoalName, setNewGoalName] = useState("");
  const [newGoalAmount, setNewGoalAmount] = useState("");
  const [newGoalSaved, setNewGoalSaved] = useState("");

  const [input, setInput] = useState("");
  const [selectedFiles, setSelectedFiles] = useState([]);
  const [isRecording, setIsRecording] = useState(false);
  const [isTranscribing, setIsTranscribing] = useState(false);
  const [pendingCommand, setPendingCommand] = useState(null);

  const endRef = useRef(null);
  const mediaRecorderRef = useRef(null);
  const audioChunksRef = useRef([]);

  /* ================== SCROLL + SAVE ================== */
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
    localStorage.setItem("aura-chat-history", JSON.stringify(messages));
  }, [messages]);

  /* ================== VOICE RECORDING ================== */
  const startRecording = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mimeType = MediaRecorder.isTypeSupported("audio/webm")
        ? "audio/webm"
        : "audio/ogg";

      mediaRecorderRef.current = new MediaRecorder(stream, { mimeType });
      audioChunksRef.current = [];

      mediaRecorderRef.current.ondataavailable = (event) => {
        if (event.data.size > 0) audioChunksRef.current.push(event.data);
      };

      mediaRecorderRef.current.onstop = async () => {
        const blob = new Blob(audioChunksRef.current, { type: mimeType });
        await transcribeAudio(blob);
        stream.getTracks().forEach((track) => track.stop());
      };

      mediaRecorderRef.current.start();
      setIsRecording(true);
    } catch (err) {
      console.error("Recording error:", err);
      alert("Microphone access denied.");
    }
  };

  const stopRecording = () => {
    if (mediaRecorderRef.current && isRecording) {
      mediaRecorderRef.current.stop();
      setIsRecording(false);
    }
  };

  const transcribeAudio = async (audioBlob) => {
    setIsTranscribing(true);
    try {
      const formData = new FormData();
      formData.append("file", audioBlob, "recording.webm");

      const response = await fetch("http://localhost:8000/api/transcribe", {
        method: "POST",
        body: formData,
      });

      const data = await response.json();
      if (data.transcript) {
        setInput(data.transcript);
        await handleSendWithText(data.transcript);
      }
    } catch (err) {
      alert("Failed to transcribe audio. Backend may be offline.");
    } finally {
      setIsTranscribing(false);
    }
  };

  const toggleRecording = () => {
    if (isRecording) stopRecording();
    else startRecording();
  };

  /* ================== SEND TEXT & FILE MESSAGE ================== */

  const handleSendWithText = async (inputText) => {
    const text = inputText || input.trim();
    if (!text && selectedFiles.length === 0) return;

    const previews =
      selectedFiles.length > 0
        ? selectedFiles.map((f) => ({
            url: URL.createObjectURL(f),
            name: f.name,
          }))
        : [];

    const userMsg = {
      id: Date.now(),
      sender: "user",
      text,
      files: previews,
    };

    const updated = [...messages, userMsg];
    setMessages(updated);
    setInput("");
    setSelectedFiles([]);

    const formData = new FormData();
    formData.append(
      "messages",
      JSON.stringify(
        updated.map((m) => ({
          sender: m.sender,
          text: m.text,
        }))
      )
    );

    if (selectedFiles.length > 0) {
      selectedFiles.forEach((file) => formData.append("files", file));
    }

    try {
      if (selectedFiles.length > 0) {
        const res = await fetch("http://localhost:8000/api/chat-file", {
          method: "POST",
          body: formData,
        });

        const data = await res.json();

        setMessages((prev) => [
          ...prev,
          {
            id: Date.now(),
            sender: "ai",
            text: data.reply || "Couldn't understand the image.",
            canDownload: data.can_download,
            reportId: data.report_id,
          },
        ]);
      } else {
        const res = await fetch("http://localhost:8000/api/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text }),
        });

        const data = await res.json();

        setMessages((prev) => [
          ...prev,
          {
            id: Date.now(),
            sender: "ai",
            text: data.reply || "I didn't understand that.",
          },
        ]);

        if (data.command) {
          setPendingCommand(data.command);
        }
      }
    } catch (e) {
      setMessages((prev) => [
        ...prev,
        {
          id: Date.now(),
          sender: "ai",
          text: "⚠️ Unable to reach AI server.",
        },
      ]);
    }
  };

  const handleSend = () => handleSendWithText(input);

  const executeCommand = async () => {
    if (!pendingCommand) return;
    try {
      const res = await fetch("http://localhost:8000/api/execute", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ command: pendingCommand }),
      });

      const data = await res.json();
      setMessages((prev) => [
        ...prev,
        {
          id: Date.now(),
          sender: "ai",
          text:
            data.executed?.status === "ok"
              ? `✓ Executed: ${pendingCommand.action} ${pendingCommand.target}`
              : `✗ Failed: ${data.executed?.reason}`,
        },
      ]);
    } catch (e) {
      setMessages((prev) => [
        ...prev,
        { id: Date.now(), sender: "ai", text: "Failed to execute command." },
      ]);
    }
    setPendingCommand(null);
  };

  const downloadReport = async (reportId) => {
    try {
      const response = await fetch(
        `http://localhost:8000/api/download-report/${reportId}`,
        { method: "POST" }
      );

      const blob = await response.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `AURA_Report_${new Date().toISOString().split("T")[0]}.pdf`;
      a.click();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      alert("Failed to download PDF.");
    }
  };

  const handleFileChange = (e) => {
    setSelectedFiles(Array.from(e.target.files || []));
  };

  /* ============================================================
     ======================= RENDER UI ===========================
     ============================================================ */

  return (
    <div className="app">
      {/* =============== SIDEBAR =============== */}
      <aside className="sidebar">
        <div className="sidebar-header">
          <div className="logo-circle">A</div>
          <div className="logo-text">Aura</div>
        </div>

        <nav className="nav">
          <div className="nav-item active">
            <span className="nav-icon">🏠</span>
            <span>Overview</span>
          </div>

          <div
            className="nav-item"
            onClick={() => setShowGoalsPanel(true)}
            style={{ cursor: "pointer" }}
          >
            <span className="nav-icon">🎯</span>
            <span>Goals</span>
          </div>

          <div className="nav-item">
            <span className="nav-icon">📄</span>
            <span>Transactions</span>
          </div>
          <div className="nav-item">
            <span className="nav-icon">📊</span>
            <span>Insights</span>
          </div>
          <div className="nav-item">
            <span className="nav-icon">⚙️</span>
            <span>Settings</span>
          </div>
        </nav>

        <div className="sidebar-footer">Powered by AI</div>
      </aside>

      {/* =============== MAIN DASHBOARD =============== */}
      <main className="main">
        <header className="main-header">
          <h1>Overview</h1>
          <select className="period-select">
            <option>This Month</option>
            <option>Last Month</option>
            <option>This Year</option>
          </select>
        </header>

        {/* ======================= NEW SEARCH BAR ======================= */}
        <div
          className="search-wrapper"
          style={{
            display: "flex",
            alignItems: "center",
            gap: "10px",
            marginTop: "10px",
            marginBottom: "25px",
          }}
        >
          <div style={{ position: "relative", flex: 1 }}>
            <span
              style={{
                position: "absolute",
                left: "12px",
                top: "50%",
                transform: "translateY(-50%)",
                color: "#9ca3af",
                fontSize: "16px",
              }}
            >
              🔍
            </span>

            <input
              type="text"
              className="search-input"
              placeholder="Search transactions, goals, insights..."
              style={{
                width: "100%",
                padding: "12px 16px 12px 40px",
                borderRadius: "10px",
                border: "1px solid #d1d5db",
                boxShadow: "0 1px 3px rgba(0,0,0,0.08)",
                fontSize: "14px",
              }}
            />
          </div>

          <button
            className="search-btn"
            style={{
              padding: "10px 18px",
              background: "#2563eb",
              color: "white",
              borderRadius: "10px",
              border: "none",
              fontWeight: 600,
              cursor: "pointer",
            }}
          >
            Search
          </button>
        </div>

        {/* ================== CARDS ================== */}
        <section className="cards-row">
          <div className="card">
            <p className="card-label">Total Balance</p>
            <p className="card-value">₹75,000</p>
          </div>
          <div className="card">
            <p className="card-label">Spent This Month</p>
            <p className="card-value">₹25,000</p>
          </div>
          <div className="card">
            <p className="card-label">Saved This Month</p>
            <p className="card-value">₹10,000</p>
          </div>
          <div className="card">
            <p className="card-label">Save ₹1,00,000</p>
            <div className="progress-bar">
              <div className="progress-filled" />
            </div>
          </div>
        </section>

        {/* ================== CHARTS ================== */}
        <section className="charts-row">
          <div className="card chart-card">
            <p className="card-label">Spending Over Time</p>
            <div className="chart-area">
              <div className="chart-line" />
            </div>
          </div>

          <div className="card chart-card">
            <p className="card-label">Spending by Category</p>
            <div className="donut-wrapper">
              <div className="donut-chart">
                <div className="donut-center" />
              </div>
            </div>
          </div>
        </section>

        {/* ================== TRANSACTIONS ================== */}
        <section className="card transactions-card">
          <div className="transactions-header">
            <p className="card-label">Recent Transactions</p>
            <p className="card-label align-right">Amount</p>
          </div>

          <div className="transactions-list">
            <div className="transaction-row">
              <div>
                <p className="transaction-date">April 30, 2024</p>
                <p className="transaction-desc">Groceries</p>
              </div>
              <p className="transaction-amount">₹2,000</p>
            </div>

            <div className="transaction-row">
              <div>
                <p className="transaction-date">April 18, 2024</p>
                <p className="transaction-desc">Electricity Bill</p>
              </div>
              <p className="transaction-amount">₹500</p>
            </div>

            <div className="transaction-row">
              <div>
                <p className="transaction-date">April 10, 2024</p>
                <p className="transaction-desc">Restaurant</p>
              </div>
              <p className="transaction-amount">₹1,200</p>
            </div>
          </div>
        </section>
      </main>

      {/* =============== AI CHAT PANEL =============== */}
      <aside className="coach-panel">
        <header className="coach-header">
          <h2>AI Money Coach</h2>
          {isTranscribing && (
            <p style={{ fontSize: "12px", color: "#6b7280" }}>
              Transcribing...
            </p>
          )}
        </header>

        {pendingCommand && (
          <div
            style={{
              background: "#fef3c7",
              padding: "12px",
              borderBottom: "1px solid #fcd34d",
            }}
          >
            <p style={{ margin: 0, fontWeight: 600 }}>Execute Command?</p>
            <p style={{ margin: "4px 0", color: "#92400e", fontSize: "12px" }}>
              {pendingCommand.action} : {pendingCommand.target}
            </p>
            <div style={{ display: "flex", gap: "8px" }}>
              <button
                onClick={executeCommand}
                style={{
                  background: "#10b981",
                  color: "white",
                  padding: "6px 12px",
                  borderRadius: "6px",
                  border: "none",
                  cursor: "pointer",
                }}
              >
                Execute
              </button>
              <button
                onClick={() => setPendingCommand(null)}
                style={{
                  background: "#6b7280",
                  color: "white",
                  padding: "6px 12px",
                  borderRadius: "6px",
                  border: "none",
                  cursor: "pointer",
                }}
              >
                Cancel
              </button>
            </div>
          </div>
        )}

        <div className="coach-bubbles">
          {messages.map((msg) => (
            <div
              key={msg.id}
              className={
                msg.sender === "user"
                  ? "message-row user-row"
                  : "message-row ai-row"
              }
            >
              {msg.sender === "ai" && (
                <div className="avatar ai-avatar">AI</div>
              )}

              <div
                className={
                  msg.sender === "user"
                    ? "coach-bubble user-bubble"
                    : "coach-bubble ai-bubble"
                }
              >
                {/* Uploaded Images */}
                {msg.files &&
                  msg.files.map((file, i) => (
                    <div key={i} style={{ marginBottom: "8px" }}>
                      <img
                        src={file.url}
                        alt={file.name}
                        style={{
                          width: "120px",
                          borderRadius: "10px",
                          display: "block",
                          marginBottom: "4px",
                        }}
                      />
                      <small>{file.name}</small>
                    </div>
                  ))}

                <p>{msg.text}</p>

                {msg.canDownload && msg.reportId && (
                  <button
                    onClick={() => downloadReport(msg.reportId)}
                    style={{
                      marginTop: "10px",
                      padding: "8px 12px",
                      background: "#3b82f6",
                      color: "white",
                      borderRadius: "8px",
                      border: "none",
                      cursor: "pointer",
                    }}
                  >
                    📄 Download Report
                  </button>
                )}
              </div>

              {msg.sender === "user" && (
                <div className="avatar user-avatar">U</div>
              )}
            </div>
          ))}

          <div ref={endRef} />
        </div>

        {/* INPUT */}
        <div className="coach-input-wrapper">
          <label className="icon-button small-icon" style={{ cursor: "pointer" }}>
            📎
            <input
              type="file"
              style={{ display: "none" }}
              multiple
              onChange={handleFileChange}
            />
          </label>

          <input
            className="coach-input"
            placeholder="Ask anything or upload bills/images..."
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={isTranscribing}
          />

          <button
            className={`icon-button small-icon ${isRecording ? "recording" : ""}`}
            onClick={toggleRecording}
            disabled={isTranscribing}
            style={{
              background: isRecording ? "#ef4444" : "white",
              color: isRecording ? "white" : "#111827",
            }}
          >
            {isRecording ? "⏹️" : "🎤"}
          </button>

          <button className="icon-button send-button" onClick={handleSend}>
            ➤
          </button>
        </div>
      </aside>

      {/* ======================= IMPROVED GOALS PANEL ======================= */}
      {showGoalsPanel && (
        <div
          style={{
            position: "absolute",
            top: 0,
            left: 0,
            width: "100%",
            height: "100%",
            background: "rgba(0,0,0,0.4)",
            display: "flex",
            justifyContent: "center",
            alignItems: "center",
            padding: "20px",
            zIndex: 10,
          }}
        >
          <div
            style={{
              background: "white",
              width: "380px",
              padding: "22px",
              borderRadius: "14px",
              boxShadow: "0 4px 20px rgba(0,0,0,0.25)",
            }}
          >
            <h3 style={{ marginBottom: "16px", fontSize: "20px" }}>
              🎯 Your Financial Goals
            </h3>

            {/* Goals List */}
            <div
              style={{
                maxHeight: "260px",
                overflowY: "auto",
                marginBottom: "14px",
              }}
            >
              {goals.length === 0 && (
                <p style={{ fontSize: "13px", color: "#666" }}>
                  No goals yet — add one below.
                </p>
              )}

              {goals.map((goal, i) => {
                const percent = Math.min(
                  100,
                  Math.floor((goal.saved / goal.amount) * 100)
                );
                const remaining = goal.amount - goal.saved;

                return (
                  <div
                    key={i}
                    style={{
                      background: "#f3f4f6",
                      padding: "12px 14px",
                      borderRadius: "10px",
                      marginBottom: "12px",
                      border: "1px solid #e5e7eb",
                    }}
                  >
                    <div
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                      }}
                    >
                      <p
                        style={{
                          margin: 0,
                          fontSize: "15px",
                          fontWeight: 600,
                        }}
                      >
                        {goal.name}
                      </p>

                      <button
                        onClick={() => {
                          const updated = goals.filter((_, idx) => idx !== i);
                          setGoals(updated);
                          localStorage.setItem(
                            "aura-goals",
                            JSON.stringify(updated)
                          );
                        }}
                        style={{
                          background: "transparent",
                          border: "none",
                          color: "#ef4444",
                          fontSize: "15px",
                          cursor: "pointer",
                        }}
                      >
                        ✖
                      </button>
                    </div>

                    <p
                      style={{
                        margin: "6px 0",
                        fontSize: "13px",
                        color: "#4b5563",
                      }}
                    >
                      Saved: ₹{goal.saved} / ₹{goal.amount}
                    </p>

                    {/* Progress Bar */}
                    <div
                      style={{
                        width: "100%",
                        height: "8px",
                        background: "#e5e7eb",
                        borderRadius: "5px",
                        marginBottom: "4px",
                      }}
                    >
                      <div
                        style={{
                          width: `${percent}%`,
                          height: "8px",
                          background: "#10b981",
                          borderRadius: "5px",
                        }}
                      ></div>
                    </div>

                    <p
                      style={{
                        margin: 0,
                        fontSize: "12px",
                        color: "#6b7280",
                      }}
                    >
                      Remaining: ₹{remaining}
                    </p>
                  </div>
                );
              })}
            </div>

            {/* Add Goal */}
            <h4 style={{ marginBottom: "10px" }}>Add New Goal</h4>

            <input
              type="text"
              placeholder="Goal name"
              value={newGoalName}
              onChange={(e) => setNewGoalName(e.target.value)}
              style={{
                width: "100%",
                marginBottom: "8px",
                padding: "10px",
                borderRadius: "8px",
                border: "1px solid #d1d5db",
              }}
            />

            <input
              type="number"
              placeholder="Total amount (₹)"
              value={newGoalAmount}
              onChange={(e) => setNewGoalAmount(e.target.value)}
              style={{
                width: "100%",
                marginBottom: "8px",
                padding: "10px",
                borderRadius: "8px",
                border: "1px solid #d1d5db",
              }}
            />

            <input
              type="number"
              placeholder="Amount saved (₹)"
              value={newGoalSaved}
              onChange={(e) => setNewGoalSaved(e.target.value)}
              style={{
                width: "100%",
                marginBottom: "14px",
                padding: "10px",
                borderRadius: "8px",
                border: "1px solid #d1d5db",
              }}
            />

            <button
              onClick={() => {
                if (!newGoalName || !newGoalAmount) return;

                const updated = [
                  ...goals,
                  {
                    name: newGoalName,
                    amount: Number(newGoalAmount),
                    saved: Number(newGoalSaved) || 0,
                  },
                ];

                setGoals(updated);
                localStorage.setItem("aura-goals", JSON.stringify(updated));

                setNewGoalName("");
                setNewGoalAmount("");
                setNewGoalSaved("");
              }}
              style={{
                width: "100%",
                background: "#2563eb",
                padding: "10px",
                borderRadius: "8px",
                color: "white",
                border: "none",
                cursor: "pointer",
                marginBottom: "10px",
              }}
            >
              ➕ Add Goal
            </button>

            <button
              onClick={() => setShowGoalsPanel(false)}
              style={{
                width: "100%",
                background: "#6b7280",
                padding: "8px",
                borderRadius: "8px",
                color: "white",
                border: "none",
                cursor: "pointer",
              }}
            >
              Close
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export default App;
