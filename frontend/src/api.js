/**
 * Lớp giao tiếp API của Su Studio với máy chủ FastAPI local.
 */

async function request(url, options = {}) {
  const res = await fetch(url, options);
  const contentType = res.headers.get('content-type') || '';
  const data = contentType.includes('application/json') ? await res.json() : await res.text();
  if (!res.ok) {
    const msg = typeof data === 'object' && data?.detail ? data.detail : String(data || res.statusText);
    throw new Error(msg);
  }
  return data;
}

export const api = {
  health: () => request('/api/health'),
  voices: () => request('/api/voices'),
  outputs: () => request('/api/outputs'),
  assets: () => request('/api/assets'),

  scrapeThreads: (url, maxComments, voiceMode) =>
    request('/api/scrape', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url, max_comments: maxComments, voice_mode: voiceMode }),
    }),

  createDemoProject: (voiceMode) =>
    request(`/api/demo-project?voice_mode=${encodeURIComponent(voiceMode)}`, {
      method: 'POST',
    }),

  saveProject: (project) =>
    request(`/api/projects/${project.job_id}/save`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(project),
    }),

  remixVoices: (jobId, voiceMode) =>
    request(`/api/projects/${jobId}/remix-voices?voice_mode=${encodeURIComponent(voiceMode)}`, {
      method: 'POST',
    }),

  reanalyzeProject: (jobId) =>
    request(`/api/projects/${jobId}/reanalyze`, {
      method: 'POST',
    }),

  redrawCard: (jobId, cardId, text, username, likesStr) =>
    request(`/api/projects/${jobId}/cards/${cardId}/redraw`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, username, likes_str: likesStr }),
    }),

  deleteCard: (jobId, cardId) =>
    request(`/api/projects/${jobId}/cards/${cardId}`, {
      method: 'DELETE',
    }),

  replaceCommentCard: (jobId, cardId) =>
    request(`/api/projects/${jobId}/cards/${cardId}/replace`, {
      method: 'POST',
    }),

  fetchMoreComments: (jobId, count = 2) =>
    request(`/api/projects/${jobId}/fetch-more-comments?count=${count}`, {
      method: 'POST',
    }),

  uploadCardImage: (jobId, cardId, file) => {
    const fd = new FormData();
    fd.append('file', file);
    return request(`/api/projects/${jobId}/cards/${cardId}/images`, {
      method: 'POST',
      body: fd,
    });
  },

  previewVoice: (payload) =>
    request('/api/preview-voice', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  renderVideo: (project) =>
    request(`/api/projects/${project.job_id}/render`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(project),
    }),

  renderStatus: (jobId) => request(`/api/render-status/${jobId}`),

  downloadBackground: (payload) =>
    request('/api/assets/backgrounds/download', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  uploadBackground: (category, file) => {
    const fd = new FormData();
    fd.append('category', category);
    fd.append('file', file);
    return request('/api/assets/backgrounds/upload', { method: 'POST', body: fd });
  },

  uploadMeme: (emotion, file) => {
    const fd = new FormData();
    fd.append('emotion', emotion);
    fd.append('file', file);
    return request('/api/assets/memes/upload', { method: 'POST', body: fd });
  },

  uploadSfx: (kind, file) => {
    const fd = new FormData();
    fd.append('kind', kind);
    fd.append('file', file);
    return request('/api/assets/sfx/upload', { method: 'POST', body: fd });
  },

  uploadBgm: (file) => {
    const fd = new FormData();
    fd.append('file', file);
    return request('/api/assets/bgm/upload', { method: 'POST', body: fd });
  },

  downloadYoutubeBgm: (payload) =>
    request('/api/assets/bgm/youtube', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  splitMemePackUrl: (payload) =>
    request('/api/assets/memes/split-pack', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  splitMemePackUpload: (file, minDur, maxDur, threshold) => {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('min_dur', String(minDur));
    fd.append('max_dur', String(maxDur));
    fd.append('scene_threshold', String(threshold));
    return request('/api/assets/memes/split-pack-upload', { method: 'POST', body: fd });
  },

  assignUntaggedMeme: (filename, emotion) =>
    request('/api/assets/memes/assign-untagged', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ filename, emotion }),
    }),

  downloadYoutubeShortMeme: (payload) =>
    request('/api/assets/memes/youtube-short', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  taskStatus: (taskId) => request(`/api/assets/tasks/${taskId}`),

  searchMyinstants: (q) => request(`/api/assets/myinstants/search?q=${encodeURIComponent(q)}`),

  importMyinstants: (payload) =>
    request('/api/assets/myinstants/import', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  downloadStarterSfxPack: () =>
    request('/api/assets/myinstants/starter-pack', { method: 'POST' }),

  deleteAsset: (relPath) =>
    request(`/api/assets/item?rel_path=${encodeURIComponent(relPath)}`, {
      method: 'DELETE',
    }),

  redditSession: (logout) => request('/api/settings/reddit-login', { method: logout ? 'DELETE' : 'POST' }),
  museExamples: () => request('/api/muse/examples'),
  museRender: (payload) => request('/api/muse/render', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
  }),
  threadsLogin: () => request('/api/settings/threads-login', { method: 'POST' }),
  threadsLogout: () => request('/api/settings/threads-login', { method: 'DELETE' }),

  saveTelegram: (payload) =>
    request('/api/settings/telegram/save', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  detectTelegramChat: (payload) =>
    request('/api/settings/telegram/detect-chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  testTelegram: (payload) =>
    request('/api/settings/telegram/test', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  sendOutputTelegram: (payload) =>
    request('/api/outputs/send-telegram', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
};
