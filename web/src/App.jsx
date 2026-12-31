import { useCallback, useEffect, useMemo, useRef, useState } from "react";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";
const PORTAL = import.meta.env.VITE_PORTAL || "player";
const PORTAL_ROLE = PORTAL === "master" ? "master_owner" : PORTAL;
const QUICK_PHRASES = ["Good luck", "Nice hand", "Thinking", "Well played"];

function canonicalizeMobile(value) {
  const digits = String(value || "").replace(/\\D/g, "");
  return digits.length === 12 && digits.startsWith("91") ? digits.slice(2) : digits;
}

function findAndMigratePlayerProfile(mobileNumber) {
  const canonical = canonicalizeMobile(mobileNumber);
  const prefix = "pokerplay-profile-";
  const canonicalKey = prefix + canonical;
  let profile = null;
  try {
    profile = JSON.parse(localStorage.getItem(canonicalKey) || "null");
    const aliases = [];
    for (let i = 0; i < localStorage.length; i += 1) {
      const key = localStorage.key(i);
      if (!key || !key.startsWith(prefix) || key === canonicalKey) continue;
      if (canonicalizeMobile(key.slice(prefix.length)) === canonical) {
        aliases.push(key);
        if (!profile) {
          try { profile = JSON.parse(localStorage.getItem(key) || "null"); } catch {}
        }
      }
    }
    if (profile) localStorage.setItem(canonicalKey, JSON.stringify(profile));
    aliases.forEach((key) => localStorage.removeItem(key));
  } catch {}
  return profile;
}

function displayCard(code) {
  if (!code) return "";
  const rank = code[0] === "T" ? "10" : code[0];
  const suit = { s: "♠", h: "♥", d: "♦", c: "♣" }[code[1]] || code[1];
  return { rank, suit, red: code[1] === "h" || code[1] === "d" };
}

function PlayingCard({ code, back = false }) {
  if (back) return <span className="playing-card card-back" aria-label="Hidden card" />;
  const card = displayCard(code);
  if (!card) return null;
  return (
    <span className={`playing-card ${card.red ? "red-card" : "black-card"}`}>
      <b>{card.rank}</b><span>{card.suit}</span>
    </span>
  );
}

async function readJson(response) {
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(body.detail || `Request failed (${response.status})`);
  }
  return body;
}

function pushTemporaryBubble(setMessages, seat, text) {
  const id = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  setMessages((current) => [...current, { id, seat, text }]);
  window.setTimeout(() => {
    setMessages((current) => current.filter((message) => message.id !== id));
  }, 5_000);
}

export default function App() {
  const [hand, setHand] = useState(null);
  const [authStep, setAuthStep] = useState("login");
  const [loginRole, setLoginRole] = useState(PORTAL_ROLE);
  const [mobile, setMobile] = useState("");
  const [otp, setOtp] = useState("");
  const [profileName, setProfileName] = useState("");
  const [profileCity, setProfileCity] = useState("");
  const [session, setSession] = useState(() => { try { return JSON.parse(localStorage.getItem("pokerplay-demo-session") || "null"); } catch { return null; } });
  const [screen, setScreen] = useState("lobby");
  const [dashboardTab, setDashboardTab] = useState("player");
  const [view, setView] = useState(null);
  const [selectedSeat, setSelectedSeat] = useState("0");
  const [capacity, setCapacity] = useState(9);
  const [variant, setVariant] = useState("NLHE");
  const [raiseTarget, setRaiseTarget] = useState("");
  const [chatText, setChatText] = useState("");
  const [messages, setMessages] = useState([]);
  const [waitingList, setWaitingList] = useState([]);
  const [sitTarget, setSitTarget] = useState(null);
  const [sitName, setSitName] = useState("");
  const [chatConnected, setChatConnected] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [activeTables, setActiveTables] = useState([]);
  const [tablesLoading, setTablesLoading] = useState(false);
  const [minimumBuyIn, setMinimumBuyIn] = useState("100");
  const [selectedTable, setSelectedTable] = useState(null);
  const [playerBuyIn, setPlayerBuyIn] = useState("");
  const socketRef = useRef(null);

  const loadPlayerView = useCallback(async (handData, seat) => {
    const token = handData?.seat_tokens?.[String(seat)];
    if (!token) return;
    const response = await fetch(`${API_BASE}/hands/${handData.hand_id}/view`, {
      headers: { "X-Seat-Token": token },
    });
    const data = await readJson(response);
    setView(data);
  }, []);

  const loadActiveTables = useCallback(async () => {
    setTablesLoading(true);
    setError("");
    try {
      const response = await fetch(`${API_BASE}/tables`);
      const data = await readJson(response);
      setActiveTables(data.tables || []);
    } catch (err) {
      setError(err.message || "Unable to load active tables.");
    } finally {
      setTablesLoading(false);
    }
  }, []);

  useEffect(() => {
    if (session?.role === "player" && dashboardTab === "find") {
      loadActiveTables();
    }
  }, [session?.role, dashboardTab, loadActiveTables]);

  const requestJoinTable = async (table, seatIndex) => {
    const amount = Number(playerBuyIn);
    if (!Number.isSafeInteger(amount) || amount < table.minimum_buy_in) {
      setError(`Minimum buy-in for this table is ${table.minimum_buy_in} chips.`);
      return;
    }
    if (!table.available_seats?.includes(seatIndex)) {
      setError("That seat is no longer available. Refresh the table.");
      await loadActiveTables();
      return;
    }
    setError("");
    try {
      const response = await fetch(`${API_BASE}/hands/${table.table_id}/sit`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ seat_index: seatIndex, player_name: session?.profile?.displayName || "Player", buy_in: amount }),
      });
      await readJson(response);
      setNotice(`Seat ${seatIndex + 1} requested with ${amount} chips. The request is waiting for the next hand.`);
      setSelectedTable(null);
      setPlayerBuyIn("");
      await loadActiveTables();
    } catch (err) {
      setError(err.message || "Unable to request this seat.");
      await loadActiveTables();
    }
  };

  const createTestHand = useCallback(async (requestedVariant = variant) => {
    if (!["owner", "master_owner"].includes(session?.role)) {
      setNotice("Table creation is available to Owner and Master Owner test accounts.");
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const response = await fetch(`${API_BASE}/hands`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          variant: requestedVariant,
          player_count: 2,
          starting_stack: 1_000,
          small_blind: 5,
          big_blind: 10,
          table_capacity: capacity,
          minimum_buy_in: Number(minimumBuyIn),
        }),
      });
      const data = await readJson(response);
      setHand(data);
      setVariant(requestedVariant);
      setScreen("table");
      const tableResponse = await fetch(`${API_BASE}/hands/${data.hand_id}/table`);
      const tableData = await readJson(tableResponse);
      setWaitingList(tableData.waiting_list || []);
      const firstSeat = String(data.state.actor_index ?? 0);
      setSelectedSeat(firstSeat);
      await loadPlayerView(data, firstSeat);
      setRaiseTarget("");
      setMessages([]);
    } catch (err) {
      setHand(null);
      setView(null);
      setError("Table connection is temporarily unavailable. Please try again shortly.");
    } finally {
      setBusy(false);
    }
  }, [capacity, loadPlayerView, minimumBuyIn, variant]);

  useEffect(() => {
    const token = hand?.seat_tokens?.[String(selectedSeat)];
    if (!hand || !token) return undefined;

    const socketBase = API_BASE.replace(/^http/, "ws");
    const socket = new WebSocket(
      `${socketBase}/hands/${hand.hand_id}/chat?seat_token=${encodeURIComponent(token)}`,
    );
    socketRef.current = socket;
    socket.onopen = () => setChatConnected(true);
    socket.onmessage = (event) => {
      try {
        const message = JSON.parse(event.data);
        if (message.type === "chat") {
          pushTemporaryBubble(setMessages, message.seat, message.text);
        } else if (message.type === "error") {
          setNotice(message.detail);
        }
      } catch {
        setNotice("Received an unreadable chat message.");
      }
    };
    socket.onclose = () => setChatConnected(false);
    socket.onerror = () => setChatConnected(false);

    return () => {
      socket.close();
      if (socketRef.current === socket) socketRef.current = null;
      setChatConnected(false);
    };
  }, [hand, selectedSeat]);

  const seats = useMemo(() => {
    return Array.from({ length: capacity }, (_, index) => {
      const angle = (index / capacity) * Math.PI * 2 - Math.PI / 2;
      return {
        index,
        left: `${50 + 43 * Math.cos(angle)}%`,
        top: `${50 + 42 * Math.sin(angle)}%`,
      };
    });
  }, [capacity]);

  const currentActor = view?.actor_index;
  const isMyTurn = view && currentActor !== null && Number(selectedSeat) === currentActor;
  const canCheckCall = Boolean(view?.legal_actions?.check_or_call);
  const canFold = Boolean(view?.legal_actions?.fold);
  const canRaise = Boolean(view?.legal_actions?.raise_to);
  const toCall = view?.to_call ?? 0;
  const minRaise = view?.raise_to?.minimum ?? 0;
  const maxRaise = view?.raise_to?.maximum ?? 0;

  const changeCapacity = async (nextCapacity) => {
    if (!hand) {
      setCapacity(nextCapacity);
      return;
    }
    try {
      const response = await fetch(`${API_BASE}/hands/${hand.hand_id}/capacity`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ table_capacity: nextCapacity }),
      });
      await readJson(response);
      setCapacity(nextCapacity);
      setNotice(`Table capacity changed to ${nextCapacity} seats.`);
    } catch (err) {
      setError(err.message);
    }
  };

  const requestSeat = async (seatIndex, playerName) => {
    if (!hand || !playerName.trim()) return;
    setError("");
    try {
      const response = await fetch(API_BASE + "/hands/" + hand.hand_id + "/sit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ seat_index: seatIndex, player_name: playerName.trim() }),
      });
      const data = await readJson(response);
      setWaitingList((current) => [...current, {
        seat_index: data.seat_index, player_name: data.player_name,
        status: data.status, buy_in: data.buy_in,
      }]);
      setNotice("Seat " + (seatIndex + 1) + " requested. You are waiting for the next hand; buy-in is 0.");
      setSitTarget(null);
      setSitName("");
    } catch (err) { setError(err.message); }
  };

  const chooseSeat = async (seat) => {
    setSelectedSeat(String(seat));
    setNotice("");
    if (hand) {
      try {
        await loadPlayerView(hand, String(seat));
      } catch (err) {
        setError(err.message);
      }
    }
  };

  const submitAction = async (action, amount) => {
    if (!hand || !isMyTurn || busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const token = hand.seat_tokens[String(selectedSeat)];
      const response = await fetch(`${API_BASE}/hands/${hand.hand_id}/actions`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Seat-Token": token,
        },
        body: JSON.stringify({ action, ...(amount ? { amount } : {}) }),
      });
      const data = await readJson(response);
      setView(data);
      setRaiseTarget("");
    } catch (err) {
      setError(err.message);
      try {
        await loadPlayerView(hand, selectedSeat);
      } catch {
        // Preserve the original action error.
      }
    } finally {
      setBusy(false);
    }
  };

  const setPreset = (percentage) => {
    if (!view?.raise_to) return;
    const pot = Math.max(1, view.total_pot || 1);
    const current = view.current_bet || 0;
    const increment = percentage === "pot"
      ? pot
      : Math.ceil((pot * percentage) / 100);
    const target = Math.max(minRaise, Math.min(maxRaise, current + increment));
    setRaiseTarget(String(target));
  };

  const sendChat = (message) => {
    const clean = message.trim();
    if (!clean) return;
    const socket = socketRef.current;
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ text: clean }));
    } else {
      pushTemporaryBubble(setMessages, Number(selectedSeat), clean);
      setNotice("Chat is local-only until the table connection is restored.");
    }
    setChatText("");
  };

  const board = view?.board || [];
  const ownCards = view?.hole_cards || [];

  const normalizedMobile = mobile.replace(/[\s-]/g, "").replace(/^\+/, "");
  const canonicalMobile = normalizedMobile.length === 12 && normalizedMobile.startsWith("91") ? normalizedMobile.slice(2) : normalizedMobile;
  const continueLogin = () => { if (!/^\d{10,15}$/.test(normalizedMobile) || (normalizedMobile.length === 12 && !normalizedMobile.startsWith("91"))) { setError("Enter a valid mobile number."); return; } setMobile(canonicalMobile); setError(""); setAuthStep("otp"); };
  const verifyDemoOtp = () => {
    if (otp !== "123456") { setError("Incorrect demo code. Please try again."); return; } setError("");
    if (PORTAL_ROLE === "player") { const saved = findAndMigratePlayerProfile(canonicalMobile); if (!saved) { setAuthStep("profile"); return; } const next = { role:"player", mobile:canonicalMobile, profile:saved }; localStorage.setItem("pokerplay-demo-session",JSON.stringify(next)); setSession(next); setDashboardTab("player"); }
    else { const next = { role:PORTAL_ROLE, mobile:canonicalMobile, testing:true }; localStorage.setItem("pokerplay-demo-session",JSON.stringify(next)); setSession(next); setDashboardTab("owner"); }
  };
  const savePlayerProfile = () => { if (!profileName.trim()) { setError("Enter your player display name."); return; } const profile = { displayName:profileName.trim(), city:profileCity.trim(), playerId:"PP-" + canonicalMobile.replace(/\D/g,"").slice(-6) }; localStorage.setItem("pokerplay-profile-" + canonicalMobile,JSON.stringify(profile)); const next = { role:"player",mobile:canonicalMobile,profile }; localStorage.setItem("pokerplay-demo-session",JSON.stringify(next)); setSession(next); setDashboardTab("player"); setError(""); };
  const signOut = () => { localStorage.removeItem("pokerplay-demo-session"); setSession(null); setHand(null); setView(null); setScreen("lobby"); setAuthStep("login"); setOtp(""); setMobile(""); };
  if (!session) return (
    <main className="app-shell auth-shell"><header className="topbar"><div className="brand-lockup"><div className="brand-mark">P</div><div><div className="brand-name">PokerPlay <span>Premium</span></div><div className="brand-subtitle">PRIVATE POKER CLUB</div></div></div></header>
    <section className="auth-wrap"><div className="auth-card"><div className="eyebrow">WELCOME TO YOUR POKER ROOM</div><h1>{authStep === "profile" ? "Create your player profile" : authStep === "otp" ? "Verify your number" : "Your game. Your table."}</h1><p>{authStep === "profile" ? "Create your player identity before entering the lobby." : authStep === "otp" ? "Enter the temporary verification code." : "Sign in to play with friends or manage your private club."}</p>{error && <div className="auth-error">{error}</div>}
    {authStep === "login" && <><div className="role-choice"><button className="chosen" type="button">{PORTAL_ROLE === "master_owner" ? "Master Owner" : PORTAL_ROLE === "owner" ? "Owner" : "Player"}</button></div><label className="auth-label">MOBILE NUMBER<input value={mobile} onChange={e=>setMobile(e.target.value)} inputMode="tel" placeholder="Enter mobile number" /></label><button className="primary-cta auth-submit" onClick={continueLogin}>SEND OTP <span>↗</span></button></>}
    {authStep === "otp" && <><label className="auth-label">6-DIGIT OTP<input value={otp} onChange={e=>setOtp(e.target.value)} inputMode="numeric" maxLength={6} placeholder="Enter code" /></label><div className="demo-code">TESTING OTP <b>123456</b></div><button className="primary-cta auth-submit" onClick={verifyDemoOtp}>VERIFY & CONTINUE <span>↗</span></button><button className="auth-back" onClick={()=>setAuthStep("login")}>Change mobile number</button></>}
    {PORTAL_ROLE === "player" && authStep === "profile" && <><label className="auth-label">PLAYER DISPLAY NAME<input value={profileName} onChange={e=>setProfileName(e.target.value)} placeholder="Your name at the table" /></label><label className="auth-label">CITY<input value={profileCity} onChange={e=>setProfileCity(e.target.value)} placeholder="Your city (optional)" /></label><button className="primary-cta auth-submit" onClick={savePlayerProfile}>SAVE PROFILE & CONTINUE <span>↗</span></button></>}<div className="auth-foot">Private tables · Player identity · Mobile friendly</div></div></section></main>
  );
  return (
    <main className="app-shell">
      <header className="topbar">
        <div className="brand-lockup">
          <div className="brand-mark">P</div>
          <div>
            <div className="brand-name">PokerPlay <span>Premium</span></div>
            <div className="brand-subtitle">PRIVATE POKER CLUB</div>
          </div>
        </div>
        <div className="main-nav"><span className="signed-in-as">{session.profile?.displayName || (session.role === "master_owner" ? "Master Owner" : ["owner", "master_owner"].includes(session.role) ? "Owner" : "Player")}</span><button onClick={signOut}>Sign out</button>
          <button className={screen === "lobby" ? "nav-active" : ""} onClick={() => setScreen("lobby")}>Lobby</button>
          {hand && <button className={screen === "table" ? "nav-active" : ""} onClick={() => setScreen("table")}>Table</button>}
        </div>
        {screen === "table" && <div className="table-meta">
          <span className="live-dot" />
          <span>{view?.status === "complete" ? "HAND COMPLETE" : variant}</span>
          <span className="meta-divider">·</span>
          <span>{view ? `${view.total_pot ?? 0} pot` : "Connecting…"}</span>
        </div>}
        {screen === "table" && <div className="top-actions">
          <div className="capacity-switch" aria-label="Table capacity">
            <button className={capacity === 9 ? "active" : ""} onClick={() => changeCapacity(9)}>9 seats</button>
            <button className={capacity === 10 ? "active" : ""} onClick={() => changeCapacity(10)}>10 seats</button>
          </div>
          <label className="variant-picker">
            <span>GAME</span>
            <select value={variant} onChange={(event) => { const next = event.target.value; setVariant(next); createTestHand(next); }}>
              <option value="NLHE">Hold'em</option>
              <option value="PLO4">PLO4</option>
              <option value="PLO5">PLO5</option>
            </select>
          </label>
          <label className="seat-picker">
            <span>VIEW SEAT</span>
            <select value={selectedSeat} onChange={(event) => chooseSeat(event.target.value)} disabled={!hand}>
              {Object.keys(hand?.seat_tokens || { 0: "", 1: "" }).map((seat) => (
                <option value={seat} key={seat}>Seat {Number(seat) + 1}</option>
              ))}
            </select>
          </label>
          <button className="new-hand-button" onClick={createTestHand} disabled={busy}>
            {busy ? "Please wait…" : "New hand"}
          </button>
        </div>}
      </header>

      {screen === "lobby" ? (
        <section className="lobby-shell">
          <div className="lobby-hero">
            <div className="hero-copy">
              <div className="eyebrow"><span className="live-dot" /> POKERPLAY PREMIUM · PRIVATE TABLES</div>
              <h1>Your game.<br /><em>Your table.</em></h1>
              <p>{["owner", "master_owner"].includes(session.role) ? "Play Texas Hold’em and Pot-Limit Omaha with your friends. Set up a private table and invite your players." : "Find active tables, request a seat and play Texas Hold’em or Pot-Limit Omaha with friends."}</p>
              <div className="hero-actions">
                {["owner", "master_owner"].includes(session.role) ? (
                  <button className="primary-cta" onClick={createTestHand} disabled={busy}>{busy ? "Creating table…" : "Create a table"} <span>↗</span></button>
                ) : (
                  <button className="primary-cta" onClick={() => setDashboardTab("find")}>Find a game <span>↗</span></button>
                )}

              </div>
              <div className="hero-proof"><span>♠</span> Private tables <i /> 2–10 seats <i /> NLHE · PLO4 · PLO5</div>
            </div>
            <div className="hero-visual">
              <div className="hero-glow" />
              <div className="hero-table">
                <div className="hero-table-ring" />
                <div className="hero-center-mark">P</div>
                <div className="hero-pot">POT <b>1,250</b></div>
                <div className="hero-board"><span>A♠</span><span>K♥</span><span>Q♦</span><span>J♣</span><span>10♠</span></div>
                <div className="hero-seat hero-seat-a"><span>BY</span><b>YOU</b></div>
                <div className="hero-seat hero-seat-b"><span>JD</span><b>PLAYER 02</b></div>
                <div className="hero-seat hero-seat-c"><span>AK</span><b>PLAYER 03</b></div>
              </div>
              <div className="hero-float-card"><span>TABLE STATUS</span><b><i /> READY TO PLAY</b><small>Private · Ready when you are</small></div>
            </div>
          </div>
          <div className="dashboard-heading">
            <div><span className="eyebrow">YOUR POKER ROOM</span><h2>Dashboard</h2></div>
            <div className="dashboard-tabs">
              {["owner", "master_owner"].includes(session.role) ? (
                <button className={dashboardTab === "owner" ? "active" : ""} onClick={() => setDashboardTab("owner")}>Owner</button>
              ) : (
                <button className={dashboardTab === "find" ? "active" : ""} onClick={() => setDashboardTab("find")}>Find a game</button>
              )}
            </div>
          </div>
          {error && <div className="error-banner" role="status">{error}</div>}
          {notice && <div className="notice-banner" role="status">{notice}</div>}
          <div className="dashboard-grid">
            <div className="dashboard-main-card">
              <div className="card-kicker">PLAYER & OWNER SPACE</div>
              <h3>{dashboardTab === "owner" ? "Build your private poker room" : dashboardTab === "find" ? "Discover a table to join" : "Ready for your next hand?"}</h3>
              <p>{dashboardTab === "owner" ? "Set up a private table with your preferred game and seat capacity." : dashboardTab === "find" ? "Choose an active table and request an open seat. Your request is sent to the table waiting list." : "Find a table, choose your game and enjoy private cards, betting controls and table chat."}</p>
              {["owner", "master_owner"].includes(session.role) && <>
                <label className="auth-label">MINIMUM BUY-IN (CHIPS)
                  <input type="number" min="1" step="1" value={minimumBuyIn} onChange={(event) => setMinimumBuyIn(event.target.value)} />
                </label>
                <button className="primary-cta compact" onClick={createTestHand} disabled={busy || !Number.isSafeInteger(Number(minimumBuyIn)) || Number(minimumBuyIn) < 1}>{busy ? "Creating…" : "Create private table"} <span>↗</span></button>
              </>}
            </div>
            <div className="dashboard-stat-card"><span>GAME FORMATS</span><b>03</b><small>Hold’em · PLO4 · PLO5</small></div>
            <div className="dashboard-stat-card"><span>TABLE CAPACITY</span><b>2–10</b><small>Flexible seat layout</small></div>
            <div className="dashboard-stat-card"><span>YOUR GAME</span><b>PREMIUM</b><small>Private tables and friendly play</small></div>
          </div>
          {session.role === "player" && dashboardTab === "find" && (
            <section className="dashboard-grid" aria-label="Active poker tables">
              <div className="dashboard-main-card">
                <div className="card-kicker">LIVE TABLES</div>
                <h3>Available games</h3>
                <button className="secondary-cta" type="button" onClick={loadActiveTables} disabled={tablesLoading}>
                  {tablesLoading ? "Refreshing…" : "Refresh tables"}
                </button>
                {tablesLoading && <p>Loading active tables…</p>}
                {!tablesLoading && activeTables.length === 0 && (
                  <p>No active tables are available right now. Check again shortly.</p>
                )}
                {!tablesLoading && activeTables.map((table) => (
                  <div className="lobby-info" key={table.table_id}>
                    <div>
                      <b>{table.variant} · {table.players_seated}/{table.table_capacity} seats</b>
                      <small>{table.waiting_count} waiting · {table.available_seats.length} open · Min buy-in {table.minimum_buy_in}</small>
                    </div>
                    <button className="primary-cta compact" type="button" onClick={() => { setSelectedTable(table); setPlayerBuyIn(String(table.minimum_buy_in)); setError(""); }}>Open Table</button>
                  </div>
                ))}
                {selectedTable && (
                  <div className="dashboard-main-card">
                    <div className="card-kicker">TABLE DETAILS</div>
                    <h3>{selectedTable.variant} · Select your seat</h3>
                    <p>Minimum buy-in: <b>{selectedTable.minimum_buy_in} chips</b>. Choose an available seat and enter at least this amount.</p>
                    <label className="auth-label">YOUR BUY-IN (CHIPS)
                      <input type="number" min={selectedTable.minimum_buy_in} step="1" value={playerBuyIn} onChange={(event) => setPlayerBuyIn(event.target.value)} />
                    </label>
                    <div className="hero-actions">
                      {selectedTable.available_seats.map((seat) => (
                        <button className="primary-cta compact" key={seat} type="button" disabled={!Number.isSafeInteger(Number(playerBuyIn)) || Number(playerBuyIn) < selectedTable.minimum_buy_in} onClick={() => requestJoinTable(selectedTable, seat)}>Select Seat {seat + 1}</button>
                      ))}
                      {!selectedTable.available_seats.length && <p>No seats are currently available.</p>}
                      <button className="secondary-cta" type="button" onClick={() => setSelectedTable(null)}>Back to tables</button>
                    </div>
                  </div>
                )}
              </div>
            </section>
          )}
          <div className="lobby-bottom-row">
            <div className="lobby-info"><span className="info-icon">♧</span><div><b>Fair play starts with the rules</b><small>Clear table rules and consistent game play.</small></div></div>
            <div className="lobby-info"><span className="info-icon">⌁</span><div><b>Designed for mobile</b><small>Responsive table layout for portrait and landscape screens.</small></div></div>
          </div>
          <div className="preview-disclaimer">EARLY WEB APP PREVIEW · SIGN-IN, REAL INVITES AND PERSISTENT TABLES ARE STILL IN DEVELOPMENT</div>
        </section>
      ) : <>
      {error && <div className="error-banner" role="status">{error}</div>}
      {notice && <div className="notice-banner" role="status">{notice}</div>}

      <section className="table-stage" aria-label="Poker table">
        <div className="felt">
          <div className="felt-inner">
            <div className="table-brand">POKERPLAY</div>
            <div className="board-area">
              <div className="pot-label">POT</div>
              <div className="pot-value">{view?.total_pot ?? "—"}</div>
              <div className="community-cards">
                {board.length
                  ? board.map((card, index) => <PlayingCard code={card} key={`${card}-${index}`} />)
                  : <span className="board-placeholder">COMMUNITY CARDS</span>}
              </div>
              {view?.status === "complete" && <div className="hand-result">HAND COMPLETE</div>}
            </div>
            <div className="table-rail-label">{variant === "NLHE" ? "NO-LIMIT TEXAS HOLD’EM" : `POT-LIMIT OMAHA ${variant.slice(-1)}`}</div>
          </div>
        </div>

        {seats.map((position) => {
          const index = position.index;
          const active = index < (view?.stacks?.length ?? 2);
          const waiting = waitingList.find((item) => item.seat_index === index);
          const selected = Number(selectedSeat) === index;
          const acting = currentActor === index;
          const cards = selected ? ownCards : [];
          const stack = view?.stacks?.[index];
          const message = [...messages].reverse().find((item) => item.seat === index);
          return (
            <div
              className={`seat-position ${active ? "occupied" : "empty"} ${selected ? "selected" : ""} ${acting ? "acting" : ""}`}
              key={index}
              style={{ left: position.left, top: position.top }}
            >
              {message && <div className="speech-bubble">{message.text}</div>}
              <button
                className="seat-card"
                onClick={() => active ? chooseSeat(index) : waiting ? setNotice(`Seat ${index + 1} is waiting for the next hand.`) : (setSitTarget(index), setSitName(""))}
                aria-label={active ? `View seat ${index + 1}` : `Request seat ${index + 1}`}
              >
                <div className="avatar">{active ? (index === Number(selectedSeat) ? "YOU" : "P" + (index + 1)) : "+"}</div>
                <div className="seat-name">{active ? (selected ? "You" : `Player ${index + 1}`) : waiting ? waiting.player_name : "Open seat"}</div>
                <div className="seat-stack">{active ? (stack ?? "—") : waiting ? "WAITING" : "—"}</div>
                {!active && <div className="sit-tag">{waiting ? "NEXT HAND" : "SIT"}</div>}
                {active && <div className="seat-status">{acting ? "TO ACT" : selected ? "YOUR SEAT" : "SEATED"}</div>}
              </button>
              {active && (
                <div className={`hole-cards ${cards.length > 2 ? "omaha-cards" : ""}`}>
                  {selected && cards.length
                    ? cards.map((card, cardIndex) => <PlayingCard code={card} key={`${card}-${cardIndex}`} />)
                    : <><PlayingCard back /><PlayingCard back /></>}
                </div>
              )}
            </div>
          );
        })}
      </section>

      {sitTarget !== null && <div className="sit-modal-backdrop" onClick={() => setSitTarget(null)}>
        <form className="sit-modal" onSubmit={(event) => { event.preventDefault(); requestSeat(sitTarget, sitName); }} onClick={(event) => event.stopPropagation()}>
          <button className="modal-close" type="button" onClick={() => setSitTarget(null)}>×</button>
          <span className="eyebrow">REQUEST A SEAT</span>
          <h3>Take seat {sitTarget + 1}</h3>
          <p>Your seat request joins the waiting list for the next hand. Your buy-in starts at zero.</p>
          <label>PLAYER NAME<input value={sitName} onChange={(event) => setSitName(event.target.value)} maxLength={32} required autoFocus placeholder="Enter your display name" /></label>
          <div className="sit-modal-actions"><button type="button" className="secondary-cta" onClick={() => setSitTarget(null)}>Cancel</button><button type="submit" className="primary-cta" disabled={!sitName.trim()}>Request seat</button></div>
        </form>
      </div>}
      <section className="control-dock">
        <div className="action-panel">
          <div className="turn-caption">
            <span className={isMyTurn ? "turn-active" : ""}>{isMyTurn ? "YOUR TURN" : currentActor === null ? "NO ACTIVE TURN" : `SEAT ${currentActor + 1} TO ACT`}</span>
            <span>{toCall > 0 ? `TO CALL ${toCall}` : "NO BET TO CALL"}</span>
          </div>
          <div className="action-buttons">
            <button className="action-button fold-button" disabled={!isMyTurn || !canFold || busy} onClick={() => submitAction("fold")}>Fold</button>
            <button className="action-button check-button" disabled={!isMyTurn || !canCheckCall || busy} onClick={() => submitAction(toCall > 0 ? "call" : "check")}>
              {toCall > 0 ? `Call ${toCall}` : "Check"}
            </button>
            <div className="raise-controls">
              <div className="raise-presets">
                <button disabled={!isMyTurn || !canRaise || busy} onClick={() => setPreset(30)}>30%</button>
                <button disabled={!isMyTurn || !canRaise || busy} onClick={() => setPreset(50)}>50%</button>
                <button disabled={!isMyTurn || !canRaise || busy} onClick={() => setPreset(80)}>80%</button>
                <button disabled={!isMyTurn || !canRaise || busy} onClick={() => setPreset("pot")}>Pot</button>
              </div>
              <div className="raise-submit">
                <input
                  type="number"
                  min={minRaise || 1}
                  max={maxRaise || undefined}
                  placeholder={canRaise ? `${minRaise}–${maxRaise}` : "Raise to"}
                  value={raiseTarget}
                  onChange={(event) => setRaiseTarget(event.target.value)}
                  disabled={!isMyTurn || !canRaise || busy}
                  aria-label="Raise to amount"
                />
                <button
                  disabled={!isMyTurn || !canRaise || busy || !raiseTarget || Number(raiseTarget) < minRaise || Number(raiseTarget) > maxRaise}
                  onClick={() => submitAction("raise_to", Number(raiseTarget))}
                >
                  Raise
                </button>
              </div>
            </div>
          </div>
          <div className="dock-footnote">
            {view ? `Blinds 5 / 10 · Stack ${view.stacks?.[Number(selectedSeat)] ?? "—"}` : "Connect the API to enable actions"}
            <span>Legal actions and betting limits are checked automatically.</span>
          </div>
        </div>

        <aside className="chat-panel">
          <div className="chat-heading">
            <span>TABLE CHAT</span>
            <span className="local-tag">{chatConnected ? "LIVE CHAT" : "CONNECTING / LOCAL"}</span>
          </div>
          <div className="quick-phrases">
            {QUICK_PHRASES.map((phrase) => (
              <button key={phrase} onClick={() => sendChat(phrase)}>{phrase}</button>
            ))}
          </div>
          <form className="chat-compose" onSubmit={(event) => { event.preventDefault(); sendChat(chatText); }}>
            <input value={chatText} onChange={(event) => setChatText(event.target.value)} placeholder="Say something…" maxLength={120} />
            <button type="submit" disabled={!chatText.trim()}>Send</button>
          </form>
          <div className="chat-hint">Messages appear briefly above the sender's seat.</div>
        </aside>
      </section>

      <footer className="bottom-note">
        <span>POKERPLAY PREMIUM</span>
        <span>Development table · Sessions currently held in memory</span>
      </footer>
      </>}
    </main>
  );
}
