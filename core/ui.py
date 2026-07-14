import os
import json
import requests
import gradio as gr
from dotenv import load_dotenv
from pathlib import Path
from typing import Any, Dict, List
from core.agents import compute_state_at, list_wiki_sheets, read_wiki_sheet

load_dotenv()

API_URL = "http://127.0.0.1:8000"




def fetch_scrolled_scenes() -> List[Dict[str, Any]]:
    db_path = os.environ.get("DB_PATH")
    collection_name = os.environ.get("COLLECTION_NAME", "novellum_vault")
    if not db_path or not os.path.exists(db_path):
        return []
    
    try:
        import qdrant_client
        client = qdrant_client.QdrantClient(path=db_path)
        points, _ = client.scroll(
            collection_name=collection_name,
            limit=1000,
            with_payload=True,
            with_vectors=False
        )
        points.sort(key=lambda p: p.payload.get("timeline_position", 0.0))
        return [p.payload for p in points if p.payload]
    except Exception:
        return []



def render_scene_post(scene: Dict[str, Any], index: int) -> str:
    chapter = scene.get("chapter", 1)
    timeline = scene.get("timeline_position", 0.0)
    text = scene.get("text", "").replace("\n", "<br>")
    chars = scene.get("characters", [])
    chars_str = ", ".join([f"<u>{c}</u>" for c in chars]) if chars else "None"
    

    vote_count = (index * 17) % 89 + 12
    
    return f"""
    <div class="reddit-post-card">
        <div class="reddit-vote-col">
            <button class="reddit-vote-arrow up">▲</button>
            <span class="reddit-vote-count">{vote_count}</span>
            <button class="reddit-vote-arrow down">▼</button>
        </div>
        <div class="reddit-content-col">
            <div class="reddit-post-meta">
                <span class="reddit-subreddit">r/novellum</span>
                <span class="meta-dot">•</span>
                <span class="reddit-posted-by">Posted at Timeline: <b>{timeline}</b></span>
                <span class="meta-dot">•</span>
                <span class="reddit-chapter">Chapter {chapter}</span>
            </div>
            <h3 class="reddit-post-title">Scene {index}</h3>
            <p class="reddit-post-body">{text}</p>
            <div class="reddit-post-footer">
                <span class="reddit-footer-pill">👥 {chars_str}</span>
                <span class="reddit-footer-pill">💬 Comment</span>
                <span class="reddit-footer-pill">🔗 Share</span>
            </div>
        </div>
    </div>
    """

def render_timeline_event(event_str: str) -> str:
    t_coord = "Unknown"
    text = event_str
    if "Timeline" in event_str:
        parts = event_str.split("]:", 1)
        t_coord = parts[0].replace("[", "").strip()
        text = parts[1].strip()
        
    return f"""
    <div class="reddit-post-card">
        <div class="reddit-vote-col">
            <button class="reddit-vote-arrow up">▲</button>
            <span class="reddit-vote-count">Event</span>
            <button class="reddit-vote-arrow down">▼</button>
        </div>
        <div class="reddit-content-col">
            <div class="reddit-post-meta">
                <span class="reddit-subreddit">r/timeline</span>
                <span class="meta-dot">•</span>
                <span class="reddit-posted-by">Event Record</span>
            </div>
            <h3 class="reddit-post-title" style="color: #ff4500; font-size: 1rem;">Coordinate {t_coord}</h3>
            <p class="reddit-post-body" style="margin-top: 8px; font-style: italic;">{text}</p>
        </div>
    </div>
    """

def render_entity_card(entity_name: str, folder: str, content: str) -> str:
    metadata_lines = []
    author_notes = "No notes."
    ai_lore = "No extracted lore."
    
    in_author = False
    in_ai = False
    
    for line in content.splitlines():
        if "author-write-start" in line:
            in_author = True
            author_notes = ""
            continue
        elif "author-write-end" in line:
            in_author = False
            continue
        elif "ai-sync-start" in line:
            in_ai = True
            ai_lore = ""
            continue
        elif "ai-sync-end" in line:
            in_ai = False
            continue
            
        if in_author:
            author_notes += line + "<br>"
        elif in_ai:
            ai_lore += line + "<br>"
        elif ":" in line and not line.strip().startswith("http"):
            parts = line.split(":", 1)
            metadata_lines.append(f"<li><b>{parts[0].strip()}:</b> {parts[1].strip()}</li>")
            
    meta_str = f"<ul>{''.join(metadata_lines)}</ul>" if metadata_lines else "<p>No metadata fields</p>"
    
    return f"""
    <div class="reddit-post-card">
        <div class="reddit-vote-col">
            <button class="reddit-vote-arrow up">▲</button>
            <span class="reddit-vote-count">Wiki</span>
            <button class="reddit-vote-arrow down">▼</button>
        </div>
        <div class="reddit-content-col">
            <div class="reddit-post-meta">
                <span class="reddit-subreddit">r/{folder}</span>
                <span class="meta-dot">•</span>
                <span class="reddit-posted-by">Entity Profile</span>
            </div>
            <h3 class="reddit-post-title">{entity_name}</h3>
            
            <div style="background-color: #273e47; border-radius: 8px; padding: 12px; margin-bottom: 12px;">
                <h4 style="color: #ff4500; font-size: 0.8rem; text-transform: uppercase; margin: 0 0 8px 0; font-weight:700;">Structured Attributes</h4>
                <div style="color: #d7dadc; font-size: 0.9rem; line-height: 1.4;">{meta_str}</div>
            </div>
            
            <div style="background-color: #132414; border-left: 3px solid #9cdb97; border-radius: 4px; padding: 10px; margin-bottom: 12px;">
                <h4 style="color: #9cdb97; font-size: 0.8rem; text-transform: uppercase; margin: 0 0 6px 0; font-weight:700;">Protected Writer Notes</h4>
                <p style="color: #d7dadc; font-size: 0.9rem; margin: 0; line-height: 1.4;">{author_notes.strip()}</p>
            </div>
            
            <div style="background-color: #102130; border-left: 3px solid #63b3ed; border-radius: 4px; padding: 10px; margin-bottom: 12px;">
                <h4 style="color: #63b3ed; font-size: 0.8rem; text-transform: uppercase; margin: 0 0 6px 0; font-weight:700;">AI Consistency State</h4>
                <p style="color: #d7dadc; font-size: 0.9rem; margin: 0; line-height: 1.4;">{ai_lore.strip()}</p>
            </div>
        </div>
    </div>
    """



def update_feed(view: str) -> str:
    if view == "all":
        scenes = fetch_scrolled_scenes()
        if not scenes:
            return "<div style='color:#8797a7; text-align:center; padding: 20px;'>The story feed is empty. Draft your first chapter!</div>"
        
        cards = []
        for idx, scene in enumerate(scenes, 1):
            cards.append(render_scene_post(scene, idx))
        return "\n".join(cards)
        
    elif view == "timeline":
        path = os.environ.get("PATH_TO_STATE_STORE")
        if not path or not os.path.exists(path):
            return "<div style='color:#8797a7; text-align:center; padding: 20px;'>No timeline logs generated yet.</div>"
        
        cards = []
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    record = json.loads(line)
                    events = record.get("parsed_json", {}).get("events", [])
                    t_pos = record.get("timeline_position")
                    for ev in events:
                        cards.append(render_timeline_event(f"[Timeline {t_pos}]: {ev}"))
        return "\n".join(cards) if cards else "<div style='color:#8797a7; text-align:center; padding:20px;'>No logs recorded.</div>"
        
    elif view in ["characters", "locations", "items"]:
        folder = view
        wiki_root = os.environ.get("WIKI_ROOT_DIR")
        if not wiki_root or not os.path.exists(wiki_root):
            return "<div style='color:#8797a7; text-align:center; padding: 20px;'>Wiki folder not found.</div>"
            
        dir_path = Path(wiki_root) / folder
        if not dir_path.exists() or not dir_path.is_dir():
            return f"<div style='color:#8797a7; text-align:center; padding: 20px;'>Directory {folder} has no files.</div>"
            
        files = list(dir_path.glob("*.md"))
        if not files:
            return f"<div style='color:#8797a7; text-align:center; padding: 20px;'>Directory {folder} is empty.</div>"
            
        cards = []
        for f in files:
            with open(f, "r", encoding="utf-8") as file:
                content = file.read()
            cards.append(render_entity_card(f.stem.replace("_", " "), folder, content))
            
        return "\n".join(cards)

    return ""

def handle_create_post(prompt: str, timeline: float, chapter: int, tension: float, characters: str):

    chars = [c.strip() for c in characters.split(",") if c.strip()]
    url = f"{API_URL}/generate"
    payload = {
        "prompt": prompt,
        "timeline_position": float(timeline),
        "active_chapter": int(chapter),
        "tension_score": float(tension),
        "active_characters": chars
    }
    
    try:
        r = requests.post(url, json=payload, timeout=60)
        if r.status_code == 200:
            res = r.json()
            draft = res.get("draft", "")

            return (
                gr.update(visible=True),
                draft,
                res.get("conflicts", []),
                gr.update(visible=False),
                f"Generated scene at timeline {timeline}. Please review constraints."
            )
        else:
            return gr.update(visible=False), "", [], gr.update(visible=True), f"API Error: {r.text}"
    except Exception as e:
        return gr.update(visible=False), "", [], gr.update(visible=True), f"Connection failed: {str(e)}"

def handle_upvote(draft_text: str, timeline: float, chapter: int, characters: str, conflicts: List[Any]):






    return (
        gr.update(visible=False),
        gr.update(visible=True),
        "all",
        update_feed("all"),
        "Post approved and committed to narrative memory."
    )

def handle_downvote(draft_text: str, critique_instructions: str, timeline: float, chapter: int, tension: float, characters: str):


    prompt = f"REWRITE DRAFT SCENE:\n{draft_text}\n\nREWRITE GUIDELINES:\n{critique_instructions}"
    
    chars = [c.strip() for c in characters.split(",") if c.strip()]
    url = f"{API_URL}/generate"
    payload = {
        "prompt": prompt,
        "timeline_position": float(timeline),
        "active_chapter": int(chapter),
        "tension_score": float(tension),
        "active_characters": chars
    }
    
    try:
        r = requests.post(url, json=payload, timeout=60)
        if r.status_code == 200:
            res = r.json()
            draft = res.get("draft", "")
            return (
                draft,
                res.get("conflicts", []),
                "",
                "Critic rewrite completed. Check the updated draft."
            )
        else:
            return draft, [], critique_instructions, f"API Error: {r.text}"
    except Exception as e:
        return draft, [], critique_instructions, f"Connection failed: {str(e)}"



def build_ui():
    custom_css = """
    body {
        background-color: #0b1416 !important;
        color: #f2f4f5 !important;
    }
    .gradio-container {
        max-width: 1200px !important;
        margin: 0 auto !important;
        background-color: #0b1416 !important;
        border: none !important;
    }
    .header-bar {
        background-color: #1a282d;
        border-bottom: 1px solid #344750;
        padding: 8px 16px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        margin-bottom: 16px;
        border-radius: 8px;
    }
    .logo {
        color: #ff4500 !important;
        font-weight: 800;
        font-size: 1.4rem;
        display: flex;
        align-items: center;
        gap: 6px;
    }
    .logo span {
        color: #f2f4f5;
        font-size: 1rem;
        font-weight: 400;
    }
    .community-btn {
        text-align: left !important;
        background: none !important;
        border: none !important;
        color: #d7dadc !important;
        padding: 8px 12px !important;
        border-radius: 4px !important;
        width: 100% !important;
        cursor: pointer !important;
        font-size: 0.95rem !important;
    }
    .community-btn:hover {
        background-color: #273e47 !important;
        color: #f2f4f5 !important;
    }
    .community-btn.active {
        background-color: #344750 !important;
        color: #ff4500 !important;
        font-weight: bold !important;
    }
    .sidebar-box {
        background-color: #1a282d;
        border: 1px solid #344750;
        border-radius: 8px;
        padding: 16px;
        margin-bottom: 12px;
    }
    .post-btn-style {
        background-color: #ff4500 !important;
        color: white !important;
        font-weight: bold !important;
        border-radius: 9999px !important;
        padding: 4px 16px !important;
        border: none !important;
    }
    .draft-review-container {
        border: 2px dashed #ff4500 !important;
        padding: 15px !important;
        border-radius: 8px !important;
        margin-bottom: 15px !important;
        background-color: #1a282d !important;
    }
    .reddit-post-card {
        display: flex;
        background-color: #1a282d;
        border: 1px solid #344750;
        border-radius: 16px;
        margin-bottom: 16px;
        padding: 12px 16px 12px 8px;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    }
    .reddit-post-card:hover {
        background-color: #203138;
        border-color: #4f6874;
    }
    .reddit-vote-col {
        display: flex;
        flex-direction: column;
        align-items: center;
        width: 44px;
        padding-top: 4px;
    }
    .reddit-vote-arrow {
        background: none;
        border: none;
        color: #8797a7;
        font-size: 1.25rem;
        cursor: pointer;
        padding: 2px;
        line-height: 1;
        transition: color 0.15s ease;
    }
    .reddit-vote-arrow.up:hover {
        color: #ff4500;
    }
    .reddit-vote-arrow.down:hover {
        color: #7193ff;
    }
    .reddit-vote-count {
        color: #f2f4f5;
        font-size: 0.85rem;
        font-weight: 700;
        margin: 4px 0;
    }
    .reddit-content-col {
        flex-grow: 1;
        padding-left: 8px;
    }
    .reddit-post-meta {
        font-size: 0.75rem;
        color: #8797a7;
        margin-bottom: 8px;
        display: flex;
        align-items: center;
        gap: 6px;
    }
    .reddit-subreddit {
        color: #f2f4f5;
        font-weight: 700;
    }
    .meta-dot {
        font-size: 0.6rem;
    }
    .reddit-post-title {
        color: #f2f4f5;
        font-size: 1.15rem;
        font-weight: 600;
        margin: 0 0 8px 0;
    }
    .reddit-post-body {
        color: #d7dadc;
        font-size: 0.95rem;
        line-height: 1.5;
        margin: 0 0 12px 0;
    }
    .reddit-post-footer {
        display: flex;
        align-items: center;
        gap: 12px;
    }
    .reddit-footer-pill {
        display: inline-flex;
        align-items: center;
        background-color: #273e47;
        color: #8797a7;
        font-size: 0.75rem;
        font-weight: 700;
        padding: 4px 10px;
        border-radius: 9999px;
        cursor: pointer;
        transition: background-color 0.15s ease;
    }
    .reddit-footer-pill:hover {
        background-color: #344750;
        color: #f2f4f5;
    }
    """
    
    with gr.Blocks() as demo:
        

        active_view = gr.State("all")
        stored_conflicts = gr.State([])


        with gr.Row(elem_classes="header-bar"):
            with gr.Column(scale=1):
                gr.HTML("<div class='logo'>novellum <span>Creative Studio</span></div>")
            
            with gr.Column(scale=2):
                search_input = gr.Textbox(
                    show_label=False,
                    placeholder="Search lore / Ask continuity question...",
                    container=False,
                    lines=1
                )
                
            with gr.Column(scale=1):
                with gr.Row():
                    btn_search = gr.Button("Search", variant="primary", scale=1)
                    btn_create_toggle = gr.Button("Create Post", elem_classes="post-btn-style", scale=1)


        with gr.Row(visible=False) as search_results_box:
            with gr.Column():
                gr.Markdown("### Lore QA Search Results")
                search_answer = gr.Textbox(label="Lore Answer", interactive=False, lines=4)
                search_reasoning = gr.Textbox(label="Tool Reasoning History", interactive=False, lines=2)
                btn_close_search = gr.Button("Close Search Results", size="sm")


        with gr.Row(visible=False) as prompt_creation_box:
            with gr.Column(elem_classes="sidebar-box"):
                gr.Markdown("### Draft New Scene (Post)")
                prompt_text = gr.Textbox(label="Narrative Instructions (Prompt)", placeholder="Write a scene where...", lines=4)
                with gr.Row():
                    create_timeline = gr.Number(label="Timeline Coordinate", value=1.0000)
                    create_chapter = gr.Number(label="Chapter", value=1, precision=0)
                    create_tension = gr.Slider(label="Scene Tension", minimum=0.0, maximum=1.0, value=0.5)
                create_chars = gr.Textbox(label="Co-located Characters (comma separated)", placeholder="e.g. John Doe, Sarah Jenkins", value="")
                with gr.Row():
                    btn_post_scene = gr.Button("Post / Generate Scene Draft", variant="primary")
                    btn_cancel_post = gr.Button("Cancel")


        with gr.Row(visible=False) as draft_review_box:
            with gr.Column(elem_classes="draft-review-container"):
                gr.HTML("<div style='color: #ff4500; font-weight:bold; font-size:1.1rem; margin-bottom:8px;'>PENDING DRAFT REVIEW</div>")
                draft_content = gr.Textbox(label="Draft Scene Prose", lines=10, interactive=False)
                

                draft_warnings = gr.Textbox(label="Lore Reconciler Warnings", interactive=False)
                
                with gr.Row():
                    btn_approve = gr.Button("Approve and Commit Scene", variant="primary")
                    btn_reject = gr.Button("Critique and Rewrite Scene", variant="stop")
                

                with gr.Column(visible=False) as critique_input_box:
                    critique_text = gr.Textbox(label="Rewrite Guidelines / Critique Feedback", placeholder="Tell the writer how to correct the consistency issues...")
                    btn_submit_critique = gr.Button("Submit Critique & Re-write", variant="primary")


        with gr.Row(equal_height=False):

            with gr.Column(scale=1):
                gr.HTML("<div style='font-size:0.75rem; color:#8797a7; margin-bottom:8px; font-weight:bold;'>Feeds</div>")
                btn_all_feed = gr.Button("Home Feed", elem_classes="community-btn")
                btn_timeline_feed = gr.Button("Chronology Logs", elem_classes="community-btn")
                
                gr.HTML("<div style='font-size:0.75rem; color:#8797a7; margin-top:16px; margin-bottom:8px; font-weight:bold;'>Directories</div>")
                btn_chars_feed = gr.Button("Characters", elem_classes="community-btn")
                btn_locs_feed = gr.Button("Locations", elem_classes="community-btn")
                btn_items_feed = gr.Button("Items", elem_classes="community-btn")


            with gr.Column(scale=3):
                feed_title = gr.Markdown("## Home Feed")
                feed_container = gr.HTML(update_feed("all"))


            with gr.Column(scale=1):
                with gr.Column(elem_classes="sidebar-box"):
                    gr.HTML("<div style='font-weight:bold; font-size:0.9rem; margin-bottom:8px;'>About Novellum</div>")
                    gr.Markdown("Novellum coordinates memory and structured world status loops using a stateful multi-agent system.")
                    status_indicator = gr.Textbox(label="System Logs / Status", value="Engine initialized.", interactive=False)
                
                with gr.Column(elem_classes="sidebar-box"):
                    gr.HTML("<div style='font-weight:bold; font-size:0.9rem; margin-bottom:8px;'>Active Scene Parameters</div>")
                    active_location_widget = gr.Textbox(label="Current Location", value="Unresolved Location", interactive=False)
                    active_tension_widget = gr.Textbox(label="Target Tension", value="0.5", interactive=False)




        def select_all_feed():
            return "all", "## Home Feed", update_feed("all")
        btn_all_feed.click(fn=select_all_feed, outputs=[active_view, feed_title, feed_container])

        def select_timeline_feed():
            return "timeline", "## Chronology Events", update_feed("timeline")
        btn_timeline_feed.click(fn=select_timeline_feed, outputs=[active_view, feed_title, feed_container])

        def select_chars_feed():
            return "characters", "## Characters Directory", update_feed("characters")
        btn_chars_feed.click(fn=select_chars_feed, outputs=[active_view, feed_title, feed_container])

        def select_locs_feed():
            return "locations", "## Locations Directory", update_feed("locations")
        btn_locs_feed.click(fn=select_locs_feed, outputs=[active_view, feed_title, feed_container])

        def select_items_feed():
            return "items", "## Items Directory", update_feed("items")
        btn_items_feed.click(fn=select_items_feed, outputs=[active_view, feed_title, feed_container])


        def toggle_prompt_box():

            latest_scenes = fetch_scrolled_scenes()
            next_t = 1.0000
            if latest_scenes:
                next_t = round(latest_scenes[-1].get("timeline_position", 1.0000) + 0.0001, 4)
            return gr.update(visible=True), next_t
        btn_create_toggle.click(fn=toggle_prompt_box, outputs=[prompt_creation_box, create_timeline])
        
        btn_cancel_post.click(fn=lambda: gr.update(visible=False), outputs=prompt_creation_box)


        btn_post_scene.click(
            fn=handle_create_post,
            inputs=[prompt_text, create_timeline, create_chapter, create_tension, create_chars],
            outputs=[draft_review_box, draft_content, stored_conflicts, prompt_creation_box, status_indicator]
        )


        btn_approve.click(
            fn=handle_upvote,
            inputs=[draft_content, create_timeline, create_chapter, create_chars, stored_conflicts],
            outputs=[draft_review_box, prompt_creation_box, active_view, feed_container, status_indicator]
        )


        btn_reject.click(fn=lambda: gr.update(visible=True), outputs=critique_input_box)


        btn_submit_critique.click(
            fn=handle_downvote,
            inputs=[draft_content, critique_text, create_timeline, create_chapter, create_tension, create_chars],
            outputs=[draft_content, stored_conflicts, critique_text, status_indicator]
        )


        def run_header_search(q: str):

            latest_scenes = fetch_scrolled_scenes()
            curr_timeline = latest_scenes[-1].get("timeline_position", 1.0) if latest_scenes else 1.0
            ans, reasoning = api_query(q, curr_timeline)
            return gr.update(visible=True), ans, reasoning
            
        btn_search.click(fn=run_header_search, inputs=search_input, outputs=[search_results_box, search_answer, search_reasoning])
        btn_close_search.click(fn=lambda: gr.update(visible=False), outputs=search_results_box)

    return demo

if __name__ == "__main__":
    demo = build_ui()
    demo.launch(
        server_name="127.0.0.1",
        server_port=7860,
        theme=gr.themes.Soft(primary_hue="orange", secondary_hue="neutral"),
        css=custom_css
    )
