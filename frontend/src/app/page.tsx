'use client';

import { useState, useEffect } from 'react';

// --- Sub-components for Cards ---

function ScenePostCard({ scene, index }: { scene: any; index: number }) {
  const voteCount = (index * 17) % 89 + 12;
  const charsStr = scene.characters && scene.characters.length > 0
    ? scene.characters.join(', ')
    : 'None';

  return (
    <div className="reddit-post-card">
      <div className="reddit-vote-col">
        <button className="reddit-vote-arrow up">+</button>
        <span className="reddit-vote-count">{voteCount}</span>
        <button className="reddit-vote-arrow down">-</button>
      </div>
      <div className="reddit-content-col">
        <div className="reddit-post-meta">
          <span className="reddit-subreddit">Stories Feed</span>
          <span className="meta-dot">•</span>
          <span className="reddit-posted-by">Posted at Timeline: <b>{scene.timeline_position}</b></span>
          <span className="meta-dot">•</span>
          <span className="reddit-chapter">Chapter {scene.chapter}</span>
        </div>
        <h3 className="reddit-post-title">Scene {index}</h3>
        <p className="reddit-post-body" dangerouslySetInnerHTML={{ __html: (scene.text || '').replace(/\n/g, '<br/>') }} />
        <div className="reddit-post-footer">
          <span className="reddit-footer-pill">Characters: {charsStr}</span>
          <span className="reddit-footer-pill">Comment</span>
          <span className="reddit-footer-pill">Share</span>
        </div>
      </div>
    </div>
  );
}

function TimelineLogCard({ log, event, index }: { log: any; event: string; index: number }) {
  return (
    <div className="reddit-post-card">
      <div className="reddit-vote-col">
        <button className="reddit-vote-arrow up">+</button>
        <span className="reddit-vote-count">Event</span>
        <button className="reddit-vote-arrow down">-</button>
      </div>
      <div className="reddit-content-col">
        <div className="reddit-post-meta">
          <span className="reddit-subreddit">Chronology Logs</span>
          <span className="meta-dot">•</span>
          <span className="reddit-posted-by">Event Record</span>
        </div>
        <h3 className="reddit-post-title" style={{ color: '#ff4500', fontSize: '1rem' }}>
          Coordinate {log.timeline_position}
        </h3>
        <p className="reddit-post-body" style={{ marginTop: '8px', fontStyle: 'italic' }}>
          {event}
        </p>
      </div>
    </div>
  );
}

function EntityProfileCard({ entity, folder }: { entity: any; folder: string }) {
  const content = entity.content || '';
  let authorNotes = "No notes.";
  let aiLore = "No extracted lore.";
  const metadataLines: string[] = [];

  let inAuthor = false;
  let inAi = false;

  content.split('\n').forEach((line: string) => {
    if (line.includes("author-write-start")) {
      inAuthor = true;
      authorNotes = "";
      return;
    } else if (line.includes("author-write-end")) {
      inAuthor = false;
      return;
    } else if (line.includes("ai-sync-start")) {
      inAi = true;
      aiLore = "";
      return;
    } else if (line.includes("ai-sync-end")) {
      inAi = false;
      return;
    }

    if (inAuthor) {
      authorNotes += line + "\n";
    } else if (inAi) {
      aiLore += line + "\n";
    } else if (line.includes(':') && !line.trim().startsWith('http')) {
      const parts = line.split(':', 2);
      metadataLines.push(`${parts[0].trim()}: ${parts[1].trim()}`);
    }
  });

  return (
    <div className="reddit-post-card">
      <div className="reddit-vote-col">
        <button className="reddit-vote-arrow up">+</button>
        <span className="reddit-vote-count">Wiki</span>
        <button className="reddit-vote-arrow down">-</button>
      </div>
      <div className="reddit-content-col">
        <div className="reddit-post-meta">
          <span className="reddit-subreddit">{folder.charAt(0).toUpperCase() + folder.slice(1)} Directory</span>
          <span className="meta-dot">•</span>
          <span className="reddit-posted-by">Entity Profile</span>
        </div>
        <h3 className="reddit-post-title">{entity.name}</h3>

        <div className="attribute-section">
          <h4>Structured Attributes</h4>
          <ul>
            {metadataLines.map((line, idx) => {
              const parts = line.split(': ', 2);
              return (
                <li key={idx}>
                  <b>{parts[0]}:</b> {parts[1]}
                </li>
              );
            })}
            {metadataLines.length === 0 && <li>No metadata fields</li>}
          </ul>
        </div>

        <div className="writer-notes-section">
          <h4>Protected Writer Notes</h4>
          <p dangerouslySetInnerHTML={{ __html: (authorNotes || '').trim().replace(/\n/g, '<br/>') || 'No notes.' }} />
        </div>

        <div className="consistency-section">
          <h4>AI Consistency State</h4>
          <p dangerouslySetInnerHTML={{ __html: (aiLore || '').trim().replace(/\n/g, '<br/>') || 'No extracted lore.' }} />
        </div>
      </div>
    </div>
  );
}

// --- Main App Page ---

export default function Home() {
  const [activeView, setActiveView] = useState<'all' | 'timeline' | 'characters' | 'locations' | 'items'>('all');
  const [feedItems, setFeedItems] = useState<any[]>([]);
  const [status, setStatus] = useState<string>('Engine initialized.');

  // Input states
  const [promptText, setPromptText] = useState('');
  const [createTimeline, setCreateTimeline] = useState('1.0000');
  const [createChapter, setCreateChapter] = useState('1');
  const [createTension, setCreateTension] = useState(0.5);
  const [createChars, setCreateChars] = useState('');

  // Draft review states
  const [draftContent, setDraftContent] = useState('');
  const [draftWarnings, setDraftWarnings] = useState<any[]>([]);
  const [showDraftReview, setShowDraftReview] = useState(false);
  const [showCritiqueBox, setShowCritiqueBox] = useState(false);
  const [critiqueText, setCritiqueText] = useState('');

  // Search states
  const [searchQuery, setSearchQuery] = useState('');
  const [searchAnswer, setSearchAnswer] = useState('');
  const [searchReasoning, setSearchReasoning] = useState('');
  const [showSearch, setShowSearch] = useState(false);

  // Box toggles
  const [showCreateBox, setShowCreateBox] = useState(false);

  const API_URL = 'http://127.0.0.1:8000';

  // Fetch Feed items
  const fetchFeedData = async () => {
    try {
      if (activeView === 'all') {
        const r = await fetch(`${API_URL}/scenes`);
        if (r.ok) {
          const data = await r.json();
          setFeedItems(data);
        }
      } else if (activeView === 'timeline') {
        const r = await fetch(`${API_URL}/timeline`);
        if (r.ok) {
          const data = await r.json();
          setFeedItems(data);
        }
      } else {
        const r = await fetch(`${API_URL}/entities/${activeView}`);
        if (r.ok) {
          const data = await r.json();
          setFeedItems(data);
        }
      }
    } catch (e) {
      console.error("Failed to load feed data: ", e);
    }
  };

  useEffect(() => {
    fetchFeedData();
  }, [activeView]);

  // Handle post generation
  const handlePostGeneration = async () => {
    const chars = createChars.split(',').map(c => c.trim()).filter(Boolean);
    setStatus('Generating scene draft...');
    try {
      const r = await fetch(`${API_URL}/generate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt: promptText,
          timeline_position: parseFloat(createTimeline) || 1.0,
          active_chapter: parseInt(createChapter) || 1,
          tension_score: createTension,
          active_characters: chars
        })
      });

      if (r.ok) {
        const res = await r.json();
        setDraftContent(res.draft || res.final_output || '');
        setDraftWarnings(res.conflicts || []);
        setShowDraftReview(true);
        setShowCreateBox(false);
        setStatus(`Generated scene at timeline ${createTimeline}. Please review constraints.`);
      } else {
        const text = await r.text();
        setStatus(`API Error: ${text}`);
      }
    } catch (e: any) {
      setStatus(`Connection failed: ${e.message}`);
    }
  };

  // Approve & Commit
  const handleApprove = () => {
    setShowDraftReview(false);
    setActiveView('all');
    fetchFeedData();
    setStatus('Post approved and committed to narrative memory.');
  };

  // Submit Critique Rewrite
  const handleSubmitCritique = async () => {
    setStatus('Submitting critique to critic agent...');
    const combinedPrompt = `REWRITE DRAFT SCENE:\n${draftContent}\n\nREWRITE GUIDELINES:\n${critiqueText}`;
    const chars = createChars.split(',').map(c => c.trim()).filter(Boolean);

    try {
      const r = await fetch(`${API_URL}/generate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt: combinedPrompt,
          timeline_position: parseFloat(createTimeline) || 1.0,
          active_chapter: parseInt(createChapter) || 1,
          tension_score: createTension,
          active_characters: chars
        })
      });

      if (r.ok) {
        const res = await r.json();
        setDraftContent(res.draft || res.final_output || '');
        setDraftWarnings(res.conflicts || []);
        setCritiqueText('');
        setShowCritiqueBox(false);
        setStatus('Critic rewrite completed. Check the updated draft.');
      } else {
        const text = await r.text();
        setStatus(`API Error: ${text}`);
      }
    } catch (e: any) {
      setStatus(`Connection failed: ${e.message}`);
    }
  };

  // Run Continuity QA Search
  const handleSearch = async () => {
    if (!searchQuery) return;
    setStatus('Searching narrative continuity...');
    try {
      const currCoord = feedItems.length > 0 && activeView === 'all'
        ? feedItems[feedItems.length - 1].timeline_position
        : 1.0;

      const r = await fetch(`${API_URL}/query`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          query: searchQuery,
          timeline_position: currCoord
        })
      });

      if (r.ok) {
        const res = await r.json();
        setSearchAnswer(res.answer || 'No answer found.');
        // Format tool history
        const hist = res.history || [];
        const histLines = hist.map((h: any, idx: number) => `${idx + 1}. Tool: ${h.tool} | Args: ${JSON.stringify(h.args)}`);
        setSearchReasoning(histLines.join('\n'));
        setShowSearch(true);
        setStatus('Search completed.');
      } else {
        const text = await r.text();
        setStatus(`API Error: ${text}`);
      }
    } catch (e: any) {
      setStatus(`Connection failed: ${e.message}`);
    }
  };

  // Auto coordinate logic
  const handleCreateToggle = () => {
    let nextT = 1.0;
    if (activeView === 'all' && feedItems.length > 0) {
      const lastT = feedItems[feedItems.length - 1].timeline_position || 1.0;
      nextT = parseFloat((lastT + 0.0001).toFixed(4));
    }
    setCreateTimeline(nextT.toString());
    setShowCreateBox(true);
  };

  return (
    <div>
      {/* --- Header --- */}
      <header className="header-bar">
        <div className="logo">
          novellum <span>Creative Studio</span>
        </div>

        <div className="search-container">
          <input
            type="text"
            className="search-input"
            placeholder="Search lore / Ask continuity question..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleSearch()}
          />
          <button className="search-btn" onClick={handleSearch}>
            Search
          </button>
        </div>

        <button className="post-btn-style" onClick={handleCreateToggle}>
          Draft Chapter
        </button>
      </header>

      {/* --- Main Dashboard Grid --- */}
      <main className="app-grid">
        {/* Left column */}
        <aside className="left-sidebar">
          <div className="sidebar-title">Feeds</div>
          <button
            className={`community-btn ${activeView === 'all' ? 'active' : ''}`}
            onClick={() => setActiveView('all')}
          >
            Home Feed
          </button>
          <button
            className={`community-btn ${activeView === 'timeline' ? 'active' : ''}`}
            onClick={() => setActiveView('timeline')}
          >
            Chronology Logs
          </button>

          <div className="sidebar-title" style={{ marginTop: '16px' }}>
            Directories
          </div>
          <button
            className={`community-btn ${activeView === 'characters' ? 'active' : ''}`}
            onClick={() => setActiveView('characters')}
          >
            Characters
          </button>
          <button
            className={`community-btn ${activeView === 'locations' ? 'active' : ''}`}
            onClick={() => setActiveView('locations')}
          >
            Locations
          </button>
          <button
            className={`community-btn ${activeView === 'items' ? 'active' : ''}`}
            onClick={() => setActiveView('items')}
          >
            Items
          </button>
        </aside>

        {/* Center column */}
        <section>
          {/* Collapsible search results */}
          {showSearch && (
            <div className="form-card" style={{ borderColor: '#ff4500' }}>
              <div className="form-title">Lore QA Search Results</div>
              <div className="form-group">
                <label>Lore Answer</label>
                <textarea
                  className="form-input"
                  style={{ height: '100px' }}
                  value={searchAnswer}
                  readOnly
                />
              </div>
              <div className="form-group">
                <label>Tool Reasoning History</label>
                <textarea
                  className="form-input"
                  style={{ height: '60px' }}
                  value={searchReasoning}
                  readOnly
                />
              </div>
              <button className="btn-secondary" onClick={() => setShowSearch(false)}>
                Close Search Results
              </button>
            </div>
          )}

          {/* Collapsible Prompt Creation Box */}
          {showCreateBox && (
            <div className="form-card">
              <div className="form-title">Draft New Chapter</div>
              <div className="form-group">
                <label>Narrative Instructions (Prompt)</label>
                <textarea
                  className="form-input"
                  placeholder="Write a scene where..."
                  value={promptText}
                  onChange={(e) => setPromptText(e.target.value)}
                  rows={4}
                />
              </div>
              <div className="form-row">
                <div className="form-group">
                  <label>Timeline Coordinate</label>
                  <input
                    type="text"
                    className="form-input"
                    value={createTimeline}
                    onChange={(e) => setCreateTimeline(e.target.value)}
                  />
                </div>
                <div className="form-group">
                  <label>Chapter</label>
                  <input
                    type="text"
                    className="form-input"
                    value={createChapter}
                    onChange={(e) => setCreateChapter(e.target.value)}
                  />
                </div>
                <div className="form-group">
                  <label>Scene Tension ({createTension})</label>
                  <input
                    type="range"
                    min="0"
                    max="1"
                    step="0.1"
                    style={{ width: '100%', marginTop: '10px' }}
                    value={createTension}
                    onChange={(e) => setCreateTension(parseFloat(e.target.value))}
                  />
                </div>
              </div>
              <div className="form-group">
                <label>Co-located Characters (comma separated)</label>
                <input
                  type="text"
                  className="form-input"
                  placeholder="e.g. John Doe, Sarah Jenkins"
                  value={createChars}
                  onChange={(e) => setCreateChars(e.target.value)}
                />
              </div>
              <div className="btn-row">
                <button className="btn-primary" onClick={handlePostGeneration}>
                  Generate Chapter Draft
                </button>
                <button className="btn-secondary" onClick={() => setShowCreateBox(false)}>
                  Cancel
                </button>
              </div>
            </div>
          )}

          {/* Collapsible Draft Review Box */}
          {showDraftReview && (
            <div className="draft-review-container">
              <div className="draft-review-title">PENDING DRAFT REVIEW</div>
              <div className="form-group">
                <textarea
                  className="form-input"
                  style={{ height: '200px' }}
                  value={draftContent}
                  readOnly
                />
              </div>

              {draftWarnings.length > 0 && (
                <div className="form-group">
                  <label>Lore Reconciler Warnings</label>
                  <textarea
                    className="form-input"
                    style={{ height: '80px', color: '#ff4500' }}
                    value={draftWarnings.map((w: any) => `[${w.severity}] ${w.description}`).join('\n')}
                    readOnly
                  />
                </div>
              )}

              <div className="btn-row">
                <button className="btn-primary" onClick={handleApprove}>
                  Approve and Commit Scene
                </button>
                <button className="btn-secondary" onClick={() => setShowCritiqueBox(true)}>
                  Critique and Rewrite Scene
                </button>
              </div>

              {showCritiqueBox && (
                <div className="form-card" style={{ marginTop: '16px', border: '1px solid #ff4500' }}>
                  <div className="form-group">
                    <label>Rewrite Guidelines / Critique Feedback</label>
                    <textarea
                      className="form-input"
                      placeholder="Specify how the writer should rewrite the draft..."
                      value={critiqueText}
                      onChange={(e) => setCritiqueText(e.target.value)}
                      rows={3}
                    />
                  </div>
                  <button className="btn-primary" onClick={handleSubmitCritique}>
                    Submit Critique & Rewrite
                  </button>
                </div>
              )}
            </div>
          )}

          {/* Home feed markdown header */}
          <div style={{ marginBottom: '16px' }}>
            <h2 style={{ fontSize: '1.2rem', fontWeight: 'bold' }}>
              {activeView === 'all' && 'Home Feed'}
              {activeView === 'timeline' && 'Chronology Events'}
              {activeView === 'characters' && 'Characters Directory'}
              {activeView === 'locations' && 'Locations Directory'}
              {activeView === 'items' && 'Items Directory'}
            </h2>
          </div>

          {/* Render Feed Cards */}
          <div className="feed-container">
            {activeView === 'all' && feedItems.map((scene, idx) => (
              <ScenePostCard key={idx} scene={scene} index={idx + 1} />
            ))}

            {activeView === 'timeline' && feedItems.flatMap((log: any, idx: number) => {
              const events = log.parsed_json?.events || [];
              return events.map((ev: string, eventIdx: number) => (
                <TimelineLogCard key={`${idx}-${eventIdx}`} log={log} event={ev} index={idx} />
              ));
            })}

            {(activeView === 'characters' || activeView === 'locations' || activeView === 'items') &&
              feedItems.map((entity, idx) => (
                <EntityProfileCard key={idx} entity={entity} folder={activeView} />
              ))
            }

            {feedItems.length === 0 && (
              <div style={{ color: '#8797a7', textAlign: 'center', padding: '40px' }}>
                No records found. Click "Draft Chapter" to write new story chapters!
              </div>
            )}
          </div>
        </section>

        {/* Right column */}
        <aside>
          <div className="sidebar-box">
            <h4>About Novellum</h4>
            <p>Novellum coordinates memory and structured world status loops using a stateful multi-agent system.</p>
            <div className="status-box">{status}</div>
          </div>

          <div className="sidebar-box">
            <h4>Active Scene Parameters</h4>
            <div className="form-group" style={{ marginBottom: '8px' }}>
              <label>Current Location</label>
              <input
                type="text"
                className="form-input"
                value={
                  feedItems.length > 0 && activeView === 'all'
                    ? "Active Passage Location"
                    : "Unresolved Location"
                }
                readOnly
              />
            </div>
            <div className="form-group">
              <label>Target Tension</label>
              <input
                type="text"
                className="form-input"
                value={
                  feedItems.length > 0 && activeView === 'all'
                    ? feedItems[feedItems.length - 1].tension_score || '0.5'
                    : '0.5'
                }
                readOnly
              />
            </div>
          </div>
        </aside>
      </main>
    </div>
  );
}
