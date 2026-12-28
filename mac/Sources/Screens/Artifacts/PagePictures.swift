// Pictures of artifacts' pages, for their cards. A card shows a picture and
// not the page: the owner didn't open it, so its code doesn't run, and a chat
// with many cards doesn't keep many web views.

import AppKit
import LinkRecords
import WebKit

/// Takes pictures of pages, behind the same walls as a page that is open.
@MainActor final class PagePictures {
    static let shared = PagePictures()

    /// A picture's size on a card.
    static let size = CGSize(width: 364, height: 148)
    /// How wide a page is laid out, before it is made small: as beside a chat,
    /// or a whole slide.
    static func pageWidth(of type: ArtifactType) -> CGFloat { type == .slides ? 1920 : 960 }

    /// The pictures taken last, by the page's text, so a card that comes
    /// back on the screen doesn't have its page drawn again.
    private let taken = NSCache<NSString, NSImage>()
    /// How often a page ran out of time, by the hash of its text.
    private var ranOut: [Int: Int] = [:]
    private let timeLimits: [Duration]
    /// The turn of the card that asked last.
    private var last: Task<Void, Never>?

    /// A page can take for good to draw, so its picture waits no longer than
    /// the limit. A busy Mac can be what is slow, and not the page, so there is
    /// a limit for each try. After the last one the page is not tried again,
    /// since each try holds up the others as long.
    init(timeLimits: [Duration] = [.seconds(5), .seconds(15)]) {
        self.timeLimits = timeLimits
        taken.countLimit = 50
    }

    /// The start of the page as it looks once loaded, or nil when no picture
    /// could be taken. One page is drawn at a time, and none for a card that
    /// is gone when its turn comes.
    func picture(of html: String, pageWidth: CGFloat = 960) async -> NSImage? {
        for _ in timeLimits where !has(html) && !Task.isCancelled {
            await takeTurn(html, pageWidth)
        }
        return taken.object(forKey: html as NSString)
    }

    /// Has the picture taken after those asked for before it.
    private func takeTurn(_ html: String, _ pageWidth: CGFloat) async {
        let before = last
        let turn = Task {
            await before?.value
            let tries = ranOut[html.hashValue, default: 0]
            guard !Task.isCancelled, tries < timeLimits.count, !has(html) else { return }
            if let picture = await take(html, pageWidth, within: timeLimits[tries]) {
                taken.setObject(picture, forKey: html as NSString)
            }
        }
        last = turn
        await withTaskCancellationHandler {
            await turn.value
        } onCancel: {
            turn.cancel()
        }
    }

    /// Whether the page's picture is there already.
    func has(_ html: String) -> Bool { taken.object(forKey: html as NSString) != nil }

    private func take(_ html: String, _ pageWidth: CGFloat, within limit: Duration) async
        -> NSImage?
    {
        let shot = PageShot()
        let timer = Task {
            try? await Task.sleep(for: limit)
            guard !Task.isCancelled else { return }
            shot.end(with: nil)
        }
        defer { timer.cancel() }
        let height = pageWidth * Self.size.height / Self.size.width
        let began = ContinuousClock.now
        let picture = await shot.take(
            html, page: CGSize(width: pageWidth, height: height), width: Self.size.width,
            within: limit)
        // The page's own wait can end a moment before the timer does, so the
        // timer can't be what counts. A page that failed sooner didn't run out.
        if picture == nil, !Task.isCancelled, began.duration(to: .now) >= limit {
            ranOut[html.hashValue, default: 0] += 1
        }
        return picture
    }
}

/// One picture being taken. Its page is in no window, so it can't take the
/// keyboard, and it is gone once the picture is there or the time is up.
@MainActor private final class PageShot {
    /// With a mouse, macOS shows a scroll bar all the time, also in a picture.
    /// Older versions of WebKit know only the second rule, and newer ones leave
    /// it out for a page that sets the width of its bars.
    private static let noScrollBars =
        "<style>*{scrollbar-width:none!important}"
        + "::-webkit-scrollbar{display:none!important}</style>"

    private var page: WalledPage? = WalledPage(pageRuns: false)
    private var waiting: CheckedContinuation<NSImage?, Never>?

    func take(_ html: String, page size: CGSize, width: CGFloat, within limit: Duration) async
        -> NSImage?
    {
        await page?.open(Self.noScrollBars + html)
        page?.view?.frame = CGRect(origin: .zero, size: size)
        // False too when the card is gone, or the time is up.
        guard await page?.opened(within: limit) == true, let view = page?.view else { return nil }
        let settings = WKSnapshotConfiguration()
        settings.snapshotWidth = NSNumber(value: Double(width))
        return await withCheckedContinuation { continuation in
            waiting = continuation
            view.takeSnapshot(with: settings) { [weak self] picture, _ in
                self?.end(with: picture)
            }
        }
    }

    /// Ends with the picture. A later end finds nobody waiting.
    func end(with picture: NSImage?) {
        page?.close()
        page = nil
        waiting?.resume(returning: picture)
        waiting = nil
    }
}
