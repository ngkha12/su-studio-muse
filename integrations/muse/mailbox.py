"""Keep existing scheduled video log commands working at the previous path."""

import sys

if __name__ == "__main__":
    from video_logs import main

    if sys.argv[1:2] == ["video"]:
        del sys.argv[1]
    elif sys.argv[1:] != ["agents"]:
        sys.exit("Chỉ hỗ trợ nhật ký TikTok. Xem python integrations/muse/video_logs.py --help.")
    main()
