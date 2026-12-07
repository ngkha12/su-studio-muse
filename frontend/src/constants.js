/**
 * Hằng số giao diện Tiếng Việt và bảng màu cảm xúc cho Su Studio.
 */

export const EMOTION_META = {
  laugh: {
    label: 'Hài Hước / Cười Xỉu',
    badgeClass: 'bg-amber-400/15 text-amber-300 border-amber-400/30',
  },
  happy: {
    label: 'Vui Vẻ / Phấn Khích',
    badgeClass: 'bg-emerald-400/15 text-emerald-300 border-emerald-400/30',
  },
  sad: {
    label: 'Buồn / Đồng Cảm',
    badgeClass: 'bg-sky-400/15 text-sky-300 border-sky-400/30',
  },
  confused: {
    label: 'Khó Hiểu / Lú Lẫn',
    badgeClass: 'bg-cyan-400/15 text-cyan-300 border-cyan-400/30',
  },
  angry: {
    label: 'Tức Giận / Cay Cú',
    badgeClass: 'bg-red-500/15 text-red-300 border-red-500/30',
  },
  shock: {
    label: 'Bất Ngờ / Quay Xe',
    badgeClass: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
  },
  sarcasm: {
    label: 'Cà Khịa / Mỉa Mai',
    badgeClass: 'bg-violet-400/15 text-violet-300 border-violet-400/30',
  },
  cringe: {
    label: 'Quê Độ / Sượng Trân',
    badgeClass: 'bg-orange-400/15 text-orange-300 border-orange-400/30',
  },
  approve: {
    label: 'Quá Chuẩn / Uy Tín',
    badgeClass: 'bg-[#C4F82A]/15 text-[#C4F82A] border-[#C4F82A]/30',
  },
  fear: {
    label: 'Hoảng Sợ / Toang Rồi',
    badgeClass: 'bg-fuchsia-500/15 text-fuchsia-300 border-fuchsia-500/30',
  },
};

export const BG_FIT_MODES = [
  { id: 'cover_9_16', label: 'Full Khung Hình (Crop 2 bên - Mặc định)' },
  { id: 'fit_16_9', label: 'Khung 16:9 Thu Gọn + Nền Mờ' },
];

export const VOICE_MODES = [
  { id: 'mix_rule', label: 'Mix Random Có Quy Luật (Đủ 6 Giọng)' },
  { id: 'nam_hong_bien', label: 'Full Thanh Niên Hóng Biến' },
  { id: 'nu_ke_chuyen', label: 'Full Chị Đẹp Kể Phốt' },
  { id: 'chi_google', label: 'Full Chị Google Vô Tri' },
  { id: 'ba_hang_xom', label: 'Full Bà Hàng Xóm Xéo Xắt' },
  { id: 'khua_tau_hai', label: 'Full Khứa Tấu Hài Nhây' },
  { id: 'ong_chu_tram_cam', label: 'Full Ông Chú Bất Lực' },
  { id: 'gemini_tts', label: 'Full Gemini Cảm Xúc AI' },
  { id: 'no_tts', label: 'Chỉ SFX (Không Giọng Đọc)' },
];

export const BG_CATEGORIES = [
  { id: 'random', label: 'Ngẫu Nhiên Toàn Kho' },
  { id: 'subway', label: 'Subway Surfers' },
  { id: 'minecraft', label: 'Minecraft Parkour' },
  { id: 'slime', label: 'Slime ASMR' },
  { id: 'carpet', label: 'Dọn Thảm ASMR' },
];

export const ROLE_LABELS = {
  main_post: 'Bài Chính',
  author_chain: 'Bài Nối Chủ Tus',
  comment: 'Bình Luận Top',
};
