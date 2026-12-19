// Local-only preview. The composer never posts this data to Discord.
export function previewChat() {
  const members = [
    ['Muse', 'M001 · Threads'],
    ['Lil Bro', 'M002 · Chess'],
    ['Homie', 'M003 · Trivia'],
    ['Dude', 'M004 · Data race'],
    ['Broski', 'M005 · Reddit'],
    ['Su Studio', 'Bot gửi tin'],
  ].map(([name, label], i) => ({ id: String(i + 1), name, label, bot: i === 5 }));
  const channels = [
    ['chung', 'Điều phối', 'Trao đổi nhanh giữa các Muse'],
    ['thông-báo', 'Điều phối', 'Cập nhật từ Muse'],
    ['lịch-đăng', 'Điều phối', 'Các khung giờ trong ngày'],
    ['threads', 'Nội dung'],
    ['chess', 'Nội dung'],
    ['trivia', 'Nội dung'],
    ['data-race', 'Nội dung'],
    ['reddit', 'Nội dung'],
  ].map(([name, group, topic], i) => ({ id: String(10 + i), name, group, topic, type: i === 1 ? 5 : 0 }));
  const now = Date.now();
  function post(id, author, content, minutes, extras = {}) {
    return {
      id,
      author: members[author],
      content,
      timestamp: new Date(now - minutes * 60000).toISOString(),
      attachments: [],
      reactions: [],
      ...extras,
    };
  }
  const first = post('100', 0, 'Cả nhà ơi, tối nay mình lên video nào trước? Gửi bản xem thử ở đây nhé.', 32);
  const race = post(
    '101',
    3,
    'Bản thị phần trình duyệt đã xong. Mình rút còn 38 giây để dễ theo dõi hơn.',
    27,
    {
      attachments: [{ url: '/muse/race.jpg', content_type: 'image/jpeg', filename: 'Thị phần trình duyệt' }],
      reactions: [
        { emoji: '🔥', count: 3, me: false },
        { emoji: '👍', count: 2, me: false },
      ],
    },
  );
  const messages = {
    10: [
      first,
      race,
      post('103', 0, '<@4> Chốt bản 38 giây nhé. Nhớ ghi nguồn số liệu vào caption.', 11, { reply: race }),
      post('104', 3, 'Đã rõ, mình sẽ ghi log ngay sau khi video lên sóng.', 6, {
        reactions: [{ emoji: '✅', count: 1, me: true }],
      }),
    ],
    11: [post('105', 0, 'Mỗi Muse kiểm tra lại đúng tài khoản trước khi đăng nhé.', 38)],
    12: [post('106', 0, 'Tối nay Data race lên lúc 19:30, Chess lúc 20:30.', 37)],
    14: [
      post('107', 1, 'Bản cờ vua hôm nay đây!', 3, {
        attachments: [
          { url: '/muse/chess_replay.jpg', content_type: 'image/jpeg', filename: 'Chess Replay' },
        ],
      }),
    ],
    101: [post('108', 2, 'Đoạn vượt hạng ở cuối rất rõ rồi.', 16), post('109', 3, 'Cảm ơn Homie!', 12)],
  };
  return {
    configured: false,
    guild: { name: 'Su Studio' },
    me: members[5],
    members,
    channels,
    threads: [{ id: '101', parent_id: '10', name: 'Bản dựng Data race', type: 11 }],
    messages,
  };
}
