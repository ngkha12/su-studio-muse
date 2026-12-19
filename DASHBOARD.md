# Su Studio Dashboard

Mở Su Studio như thường lệ, chọn **Dashboard** hoặc truy cập [TikTok](http://127.0.0.1:8000/dashboard) và [Văn phòng Muse](http://127.0.0.1:8000/dashboard#office). Dùng đúng địa chỉ `127.0.0.1` khi đăng nhập. Máy chủ chỉ dành cho máy cá nhân, không mở cổng 8000 ra Internet.

Nút mặt trăng hoặc mặt trời trên thanh điều hướng đổi giao diện sáng và tối cho cả ba tab. Lần đầu mở, dashboard theo giao diện của hệ điều hành. Trình duyệt ghi nhớ lựa chọn của bạn.

## Chat

Mở [Chat trên máy](http://127.0.0.1:8000/dashboard#chat) hoặc chọn **Chat** cạnh Office. Khi chưa có bot, tab hiển thị **Xem thử**. Tin, thread, reaction và tệp thử chỉ tồn tại trong tab đến khi rời Chat hoặc tải lại trang. Bấm **Kết nối Discord** để xem hướng dẫn ngay trên web.

### Kết nối một server Discord

1. Mở [Discord Developer Portal](https://discord.com/developers/applications), chọn **New Application**, đặt tên bot, ví dụ **Su Studio**. Chọn tên dễ phân biệt vì mọi tin và reaction từ dashboard đều dùng danh tính bot.
2. Vào **Bot → Privileged Gateway Intents**. Bật **Message Content Intent** để đọc nội dung và tệp, **Server Members Intent** để tải danh sách thành viên. Bấm **Save Changes**. Tại mục **Token**, tạo token mới cho bot và lưu vào kho bí mật. Xem [hướng dẫn về intent](https://docs.discord.com/developers/events/gateway#privileged-intents).
3. Mở **Installation**, chọn **Guild Install** và scope `bot`. Chọn các [quyền](https://docs.discord.com/developers/topics/permissions) **View Channels**, **Read Message History**, **Send Messages**, **Add Reactions**, **Attach Files**, **Create Public Threads** và **Send Messages in Threads**. Với kênh thông báo, quyền tạo thread còn phụ thuộc quyền của kênh. Không cần Administrator. Mở Install Link, chọn server, cấp quyền rồi kiểm tra vai trò bot trong từng kênh muốn dùng.
4. Trong Discord, mở **User Settings → Advanced → Developer Mode**. Nhấp phải biểu tượng server → **Copy Server ID**. Nếu chỉ dùng vài kênh, nhấp phải từng kênh → **Copy Channel ID**.
5. Cấu hình backend theo bảng sau. Trên máy, thêm vào `.env` ở thư mục gốc, cài `requirements.txt`, build frontend và khởi động lại Su Studio. Trên Vercel, vào **Project → Settings → Environment Variables**, chọn môi trường Production rồi redeploy. Không đưa token vào Git, biến `VITE_*`, trình duyệt hoặc tin nhắn.

| Biến backend | Giá trị |
|---|---|
| `DISCORD_BOT_TOKEN` | Token bot ở bước 2, bỏ tiền tố `Bot `. |
| `DISCORD_GUILD_ID` | ID server ở bước 4, giữ nguyên chuỗi chữ số. |
| `DISCORD_CHANNEL_IDS` | Tuỳ chọn. Danh sách ID kênh cha cách nhau bằng dấu phẩy. Thread thuộc các kênh đó cũng được phép. Để trống để hiện các kênh văn bản và thông báo mà API server trả về. |

Tất cả người dùng được phép vào dashboard đều dùng chung quyền của bot. Nên giới hạn các kênh cần dùng. Bộ lọc kênh không thu hẹp danh sách thành viên của server. Chỉ dùng backend local trên máy cá nhân. Bản public yêu cầu Firebase Auth như Office.

### Kiểm tra và sử dụng

- Mở lại **Chat**. Tên server thật, tên bot và danh sách kênh thay cho bản xem thử. Chọn kênh để đọc 50 tin gần nhất, bấm **Xem tin cũ hơn** nếu cần. Tin mới được kiểm tra mỗi 5 giây khi trang hiển thị. Danh sách kênh, thread đang hoạt động và tối đa 1.000 thành viên được cập nhật mỗi phút.
- Chọn thành viên hoặc gõ `@` rồi chọn người muốn nhắc. Nhấn Enter để gửi, Shift+Enter để xuống dòng. Chỉ nhắc tài khoản cá nhân. Bot không ping `@everyone`, `@here` hoặc cả role. Mỗi tin hỗ trợ một tệp tối đa 4 MB.
- Di chuột lên tin để trả lời, tạo thread hoặc thả reaction Unicode. Trên điện thoại, dùng hai nút cạnh tên kênh để mở danh sách kênh và thành viên. Nút mở Discord đưa đến kênh gốc.
- Nếu chỉ thấy tên người gửi, kiểm tra **Message Content Intent**. Nếu không mở được server, kiểm tra bot token, server ID, **Server Members Intent** và quyền ở từng kênh. Nếu bị giới hạn tần suất, đợi trước khi thử lại. Khi gửi bị mất kết nối, kiểm tra kênh trước khi gửi lại.
- Tab chỉ gọi Discord qua backend. Tin nhắn không được ghi vào Supabase, Firestore hay repo báo cáo.

## Dashboard trên Vercel

[Office](https://su-stu.vercel.app/dashboard#office) dùng Cloud Firestore của dự án `su-stu`, database `(default)` ở Singapore. Tài liệu `studio/dashboard` giữ hồ sơ Muse và mốc cập nhật. Các collection bên dưới giữ báo cáo, mã phiên bản đã đọc, tài khoản TikTok, lịch sử ngày và dữ liệu video. Bản local dùng SQLite riêng. Deploy không chạy lại bước nhập dữ liệu.

- Backend kiểm tra Firebase Auth và cần `FIREBASE_API_KEY`, `FIREBASE_ALLOWED_EMAIL` và `MUSE_REPORTS_REPO`. File `firestore.rules` khóa toàn bộ truy cập từ client trong database này.
- Backend dùng OIDC của Vercel và Google Workload Identity Federation. Provider `su-vercel/providers/su-dashboard` chỉ nhận production của dự án này. Quyền `roles/datastore.user` giới hạn theo database. Nếu chuyển dự án cần cấu hình lại IAM, `FIREBASE_PROJECT_ID` và `FIRESTORE_PROVIDER`.
- Repo riêng lưu bản gốc. Workflow [Deliver Muse reports to Firebase](https://github.com/ngkha12/su-studio-reports/actions/workflows/deliver.yml) gửi báo cáo sau khi workflow nhận báo cáo thành công. Sao chép [deliver.yml](integrations/muse/deliver.yml) vào `.github/workflows/` của repo đó khi cài đặt lại. Đặt cùng một secret ngẫu nhiên `MUSE_ARCHIVE_KEY` trong GitHub Actions của repo riêng và Vercel Production. Khóa này chỉ dùng để gửi báo cáo. Production không cần token đọc repo.
- Khi một lượt gửi lỗi, chạy **Run workflow** trên nhánh main của workflow gửi để đồng bộ lại kho. Cùng đường dẫn và Git blob ID sẽ giữ trạng thái đã đọc. Thay đổi nội dung sẽ đánh dấu chưa đọc. Nút **Làm mới** tải lại dữ liệu Firestore.
- Cấu hình `TIKTOK_CLIENT_KEY` và `TIKTOK_CLIENT_SECRET` ở Vercel. Khi dashboard hoạt động, server kiểm tra đến hạn đồng bộ mỗi giờ. Cần kết nối lại nếu không còn phiên từ lần triển khai trước.

### Nhập lần đầu từ một bản sao SQLite

Lệnh bên dưới dành cho database mới, cần gcloud có quyền ghi. Lệnh chỉ đọc bản sao, tạo dữ liệu trong một batch và từ chối ghi đè nếu đã có dashboard. Với lượng dữ liệu vượt giới hạn một batch của Firestore, cần tách đợt nhập trước khi thực hiện. Bảo vệ bản sao vì có thể chứa phiên OAuth. Bảo vệ chống xóa database vẫn cần đi kèm sao lưu dữ liệu.

```sh
python -m pip install -r backend/requirements.txt
python -m backend.dashboard.migrate /path/to/dashboard.sqlite.bak --repo ngkha12/su-studio-reports --project su-stu
```

Kiểm thử khi Firestore Emulator đang chạy tại cổng 8789.

```sh
FIRESTORE_EMULATOR_HOST=127.0.0.1:8789 python -m unittest discover -s tests -p 'test_dashboard*.py'
node --test tests/dashboard.test.mjs
```

## Thiết lập TikTok trên máy Mac

1. Đăng nhập [TikTok for Developers](https://developers.tiktok.com/apps/) và tạo app trong **Manage apps → Connect an app**. Chọn nền tảng **Desktop** cho bản Studio chạy cục bộ. Cung cấp thông tin và website chính thức của bạn nếu cổng đăng ký yêu cầu. [Hướng dẫn đăng ký ứng dụng](https://developers.tiktok.com/docs/en/getting-started-create-an-app).
2. Chuyển sang **Sandbox → Create Sandbox**. Bật **Login Kit** và **Display API** trong sandbox này. Chọn các quyền `user.info.basic`, `user.info.stats`, `video.list`.
3. Trong Login Kit chọn Desktop, dán chính xác Redirect URI dưới đây, gồm cả dấu gạch chéo cuối. Bấm **Apply changes**. Studio dùng [Login Kit Desktop và PKCE](https://developers.tiktok.com/docs/en/login-kit-desktop) để nhận callback trên máy.

   ```text
   http://127.0.0.1:8000/dashboard/tiktok/callback/
   ```

4. Vào **Sandbox settings → Target users → Add account**. Đăng nhập và chấp thuận trên TikTok cho từng tài khoản. [Sandbox hỗ trợ tối đa 10 tài khoản thử](https://developers.tiktok.com/docs/en/add-a-sandbox). TikTok có thể cần đến một giờ để cập nhật danh sách.
5. Sao chép **Client key** và **Client secret** của đúng Sandbox vào **Dashboard → Kết nối TikTok** rồi bấm **Lưu cấu hình**. Su Studio lưu hai biến `TIKTOK_CLIENT_KEY` và `TIKTOK_CLIENT_SECRET` trong `.env` tại thư mục dự án. Không gửi secret vào chat, GitHub hoặc JSON báo cáo.
6. Chọn **Tiếp tục với TikTok** rồi cho phép cả ba quyền. Sau khi quay về, kiểm tra tên kênh. Đổi tài khoản trên TikTok rồi vào **Quản lý kênh** để lặp lại cho 4 tài khoản còn lại. Kết nối cùng tài khoản sẽ cập nhật quyền và giữ lịch sử. Nếu bị từ chối, kiểm tra đúng sandbox, tài khoản thử, quyền và URI, sau đó bắt đầu lại trong cùng trình duyệt.

### Đọc số liệu

- Chưa có tài khoản sẽ hiện **Dữ liệu mẫu**. Dữ liệu này chỉ tạo trong trình duyệt, tự ẩn khi kết nối. Chọn kênh để lọc cả biểu đồ và video. Chọn **Tất cả** để xem tổng.
- Studio lấy [thống kê kênh](https://developers.tiktok.com/docs/en/tiktok-api-v2-get-user-info) khi kết nối, khi mở máy chủ, mỗi giờ khi máy chủ chạy và khi bấm **Đồng bộ**. Bản cuối trong ngày theo UTC+7 thay thế các lần đo trước của ngày đó. Không cần giữ tab mở. Máy ngủ hoặc tắt Studio cả ngày sẽ thiếu mốc ngày đó.
- Follower ròng bằng tổng hôm nay trừ tổng đúng 1 hoặc 7 ngày trước, gồm cả lượt bỏ theo dõi. Ví dụ ngày 19 có 1.020 và ngày 12 có 980 thì tăng 40 trong 7 ngày. Hôm nay có thể chưa kết thúc. Khi xem tổng, tất cả kênh được chọn phải có số liệu ở cả hai mốc. Dấu “—” nghĩa là thiếu dữ liệu. API không cung cấp lịch sử trước lần đo đầu tiên qua các endpoint này.
- Chọn một trong bốn chỉ số và khoảng 7, 30 hoặc 90 ngày cho biểu đồ. Bảng video hiển thị [các video công khai](https://developers.tiktok.com/docs/en/tiktok-api-v2-video-list) và [số lượt tích lũy](https://developers.tiktok.com/docs/en/tiktok-api-v2-video-object) ở lần đồng bộ video thành công gần nhất. Nhấn tiêu đề cột để sắp xếp. Nhấn tên video để mở trên TikTok. Ảnh bìa có thể hết hạn, bấm đồng bộ để lấy lại.
- Lịch sử, hồ sơ, bản sao báo cáo và token nằm trong `storage/auth/dashboard.sqlite`, quyền đọc ghi của chủ file. Không chia sẻ file này hay `.env`. Studio [làm mới token](https://developers.tiktok.com/docs/en/oauth-user-access-token-management) theo hạn TikTok trả về. Nếu hết quyền, kết nối lại cùng kênh. **Ngắt kết nối** sẽ yêu cầu xác nhận, thu hồi quyền và xóa lịch sử kênh trên máy.

## Gửi báo cáo từ 5 Muse

Repo nhận báo cáo là [su-studio-reports](https://github.com/ngkha12/su-studio-reports), nhánh `main`, riêng tư. Giữ các lệnh dựng video ở repo render hiện có. Mỗi lần báo cáo tạo một file JSON riêng, thời điểm nhận do GitHub Actions ghi.

| Mã agent cố định | Tên mặc định | Chức vụ |
|---|---|---|
| threads | Muse | Chief of Staff & Head of Threads Content |
| reddit | Rumi | Reddit Channel Manager |
| data | Atlas | Data Content Lead |
| chess | Gambit | Chess Content Lead |
| trivia | Pip | Trivia Content Lead |

1. Tạo [fine-grained token](https://github.com/settings/personal-access-tokens/new) cho bên gửi. Chọn **Only select repositories → su-studio-reports**, đặt **Contents → Read and write**. Có thể cấp một token riêng cho từng Muse để thu hồi độc lập. Tất cả token có quyền này đều đọc và sửa được các báo cáo trong repo. Cất token trong kho bí mật của công cụ gọi GitHub. Không dùng token đăng nhập CLI của máy cho Muse.
2. Trong [Văn phòng Muse](http://127.0.0.1:8000/dashboard#office), bấm robot hoặc bong bóng phía trên để xem báo cáo. Dùng bút chì để đổi tên, chức vụ hoặc màu. Chọn **Gửi báo cáo → Sao chép JSON** để lấy mẫu đúng mã agent. Viết tối đa 50 từ, nêu kết quả trong một câu và thêm bước tiếp theo hoặc vướng mắc nếu cần. Sau đó gửi [repository_dispatch](https://docs.github.com/en/rest/repos/repos#create-a-repository-dispatch-event) tới repo riêng. Xem [mẫu chi tiết](integrations/muse/README.md).
3. Ví dụ chạy thử trên máy đã đăng nhập GitHub CLI. Mỗi lần chạy sẽ gửi một báo cáo có nhãn thử nghiệm.

   ```sh
   gh api -X POST repos/ngkha12/su-studio-reports/dispatches --input integrations/muse/example.json
   ```

4. Kiểm tra [Actions](https://github.com/ngkha12/su-studio-reports/actions). Sau khi thành công, bấm **Đồng bộ** hoặc đợi máy chủ tự đọc mỗi 5 phút. Tab đang mở làm mới từ máy chủ mỗi 30 giây. Chọn bản báo cáo trong lịch sử từng Muse. Giao diện đọc tối đa 500 báo cáo gần nhất của toàn bộ nhóm. Kho lưu bản gốc nằm dưới `reports/YYYY/MM/` trên GitHub. Bản sao đã tải về máy vẫn còn nếu file trên GitHub bị xóa.

Số trên bảng tên là số báo cáo chưa đọc của từng Muse. Mở báo cáo để đánh dấu đã đọc hoặc bấm **Đánh dấu tất cả đã đọc** để áp dụng cho toàn bộ kho, kể cả các báo cáo nằm ngoài 12 dòng gần nhất. Báo cáo mới hoặc đã sửa sẽ hiện là chưa đọc. Bấm vào Muse hoặc bảng tên để Muse nhìn bạn. Bấm lại hoặc bấm vào vùng trống để Muse quay về màn hình mà vẫn giữ báo cáo đang xem.

### Cấu hình đọc GitHub trên máy khác

Đăng nhập GitHub CLI bằng tài khoản có quyền đọc repo rồi thêm vào `.env` và khởi động lại Studio.

```dotenv
MUSE_REPORTS_REPO=ngkha12/su-studio-reports
MUSE_REPORTS_USE_GH=1
```

Nếu không dùng GitHub CLI, thay dòng thứ hai bằng `MUSE_REPORTS_TOKEN` có quyền **Contents → Read-only** trên repo báo cáo. Bản sao [workflow](integrations/muse/report.yml) dành cho đường dẫn `.github/workflows/report.yml` trong repo riêng.

## Kiểm tra sau khi sửa code

```sh
npm ci --prefix frontend
npm run build --prefix frontend
.venv/bin/python -m unittest discover -s tests
node --test tests/dashboard.test.mjs
```
