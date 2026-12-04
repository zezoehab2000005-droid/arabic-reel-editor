// Frame.io (next.frame.io, V4) comment reader. Claude runs this with the in-app browser's javascript tool on an open
// player page (`/view/<id>`) after Ziad signed in. Read-only: it only reads the comments panel already on the screen.
// It scrolls the comments list to the end (the list is virtual), then returns one JSON object:
//   {asset, url, folder_path, version: "2 of 3", comments: [{n, author, ago, tc, text, replies: [...], done}]}
// Save the result with frameio_notes.py (see references/frameio.md). Comments panel empty? Wait 2 s and run again:
// the panel renders late when the window is hidden.
(async () => {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const seen = new Map();
  const grab = () => {
    for (const a of document.querySelectorAll('[data-testid="comment-author-name"]')) {
      const card = a.closest('header')?.parentElement;
      if (!card) continue;
      const head = card.querySelector('header');
      const num = (head.innerText.match(/#\s*(\d+)/) || [])[1];
      const tc = card.querySelector('[data-testid="comment-prefix-timestamp"]')?.innerText.trim() || '';
      // the comment text = the card's text minus header, timestamp and footer buttons
      const body = [...card.querySelectorAll(':scope > div > span, :scope > div > div > span')]
        .map(s => s.innerText.trim()).filter(t => t && t !== tc);
      const text = body.join(' ').trim();
      const author = a.innerText.trim();
      const ago = head.querySelectorAll('span')[3]?.innerText.trim() || '';
      const isReply = !num;
      const key = (num || 'r') + '|' + author + '|' + tc + '|' + text;
      if (!seen.has(key)) seen.set(key, {n: num ? +num : null, author, ago, tc, text, reply: isReply,
        done: !!card.querySelector('[aria-checked="true"], [data-completed="true"]')});
    }
  };
  const list = document.querySelector('[data-testid="comment-tab-container"]') || document.body;
  const scroller = [...list.querySelectorAll('*')].find(e => e.scrollHeight > e.clientHeight + 20 &&
    getComputedStyle(e).overflowY.match(/auto|scroll/));
  grab();
  if (scroller) {
    scroller.scrollTop = 0; await sleep(300); grab();
    for (let i = 0; i < 200 && scroller.scrollTop + scroller.clientHeight < scroller.scrollHeight - 2; i++) {
      scroller.scrollTop += scroller.clientHeight * 0.8; await sleep(250); grab();
    }
  }
  // attach replies to the comment above them (order on screen)
  const out = [];
  for (const c of seen.values()) {
    if (c.reply && out.length) out[out.length - 1].replies.push({author: c.author, text: c.text});
    else out.push({...c, replies: []});
  }
  // the virtual list may not render its last cards while the window is hidden: the timeline markers carry EVERY
  // comment's text (no timecode), so add the ones the panel missed with tc "" (Claude finds the moment by LOOKING).
  const norm = t => t.replace(/\s+/g, ' ').trim();
  const have = new Set(out.map(c => norm(c.text)));
  for (const m of document.querySelectorAll('[data-testid^="comment-bar-dot-container-"]')) {
    const text = norm(m.querySelector('[role="tooltip"]')?.innerText || '');
    if (!text || have.has(text)) continue;
    have.add(text);
    out.push({n: null, author: (m.getAttribute('aria-label') || '').replace(/'s comment$/, ''), ago: '', tc: '',
              text, done: false, replies: [], from_marker: true});
  }
  const crumbs = [...document.querySelectorAll('nav a, header a')].map(a => a.innerText.trim()).filter(Boolean);
  const ver = (document.body.innerText.match(/\b(\d+) of (\d+)\b/) || [])[0] || '';
  return {asset: document.title.replace(/ - .*? - Frame\.io$/, ''), url: location.href, folder_path: crumbs.join(' / '),
          version: ver, read_at: new Date().toISOString(), comments: out.map(({reply, ...c}) => c)};
})()
