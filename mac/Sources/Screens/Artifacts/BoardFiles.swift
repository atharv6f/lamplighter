// A whiteboard as a picture or a PDF, made from its page on this Mac.

import AppKit
import Core
import LinkRecords
import WebKit

/// The files a whiteboard can be saved as.
enum BoardFiles {
    /// The kinds of file, or none when the artifact is no whiteboard.
    @MainActor static func kinds(_ shown: ShownArtifact) -> [ArtifactFileKind] {
        guard shown.artifact.type == .whiteboard else { return [] }
        return [
            ArtifactFileKind("Picture", of: shown.artifact, ending: "png") {
                await pdf(of: shown).flatMap { picture(of: $0) }
            },
            ArtifactFileKind("PDF", of: shown.artifact, ending: "pdf") { await pdf(of: shown) },
        ]
    }

    /// The whole board on one page, drawn in a page no one sees. The page in
    /// the window may be smaller than the board.
    @MainActor static func pdf(of shown: ShownArtifact) async -> Data? {
        let drawing = await BoardDrawing.drawn(shown)
        let page = WalledPage()
        defer { page.close() }
        guard let height = await height(of: drawing.page, width: drawing.pageWidth, in: page)
        else { return nil }
        return await pdf(of: page, CGRect(x: 0, y: 0, width: drawing.pageWidth, height: height))
    }

    /// Opens one of the app's own pages where no one sees it, and gives how
    /// tall it is.
    @MainActor static func height(of html: String, width: Double, in page: WalledPage) async
        -> Double?
    {
        await page.show(html)
        guard let view = page.view else { return nil }
        // WebKit slows a page nobody sees, unless told otherwise.
        view.configuration.preferences.inactiveSchedulingPolicy = .none
        view.frame = CGRect(x: 0, y: 0, width: width, height: 100)
        // The page is short and the app's own, so ten seconds are plenty.
        for _ in 0..<500 where page.state == .opening {
            guard (try? await Task.sleep(for: .milliseconds(20))) != nil else { return nil }
        }
        let measured = try? await view.callAsyncJavaScript(
            "return document.documentElement.scrollHeight", arguments: [:],
            contentWorld: PageScripts.world)
        return page.state == .open ? measured as? Double : nil
    }

    /// A piece of an open page as a PDF.
    @MainActor static func pdf(of page: WalledPage, _ piece: CGRect) async -> Data? {
        let asked = WKPDFConfiguration()
        asked.rect = piece
        return try? await page.view?.pdf(configuration: asked)
    }

    /// The first page of a PDF as a PNG: this many dots for each point, or
    /// fewer when that would be more than most apps open.
    static func picture(of pdf: Data, dots: Double = 2) -> Data? {
        guard let source = CGDataProvider(data: pdf as CFData),
            let page = CGPDFDocument(source)?.page(at: 1),
            let colors = CGColorSpace(name: CGColorSpace.sRGB)
        else { return nil }
        let size = page.getBoxRect(.mediaBox).size
        let scale = min(dots, 8000 / max(size.width, size.height, 1))
        guard
            let context = CGContext(
                data: nil, width: Int(size.width * scale), height: Int(size.height * scale),
                bitsPerComponent: 8, bytesPerRow: 0, space: colors,
                bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
        else { return nil }
        context.scaleBy(x: scale, y: scale)
        context.drawPDFPage(page)
        return context.makeImage().flatMap {
            NSBitmapImageRep(cgImage: $0).representation(using: .png, properties: [:])
        }
    }
}
