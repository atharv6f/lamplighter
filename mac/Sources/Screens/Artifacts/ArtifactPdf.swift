// Any artifact as a PDF, made from its page on this Mac, and all tabs of one
// as a single PDF.

import AppKit
import Core
import LinkRecords
import PDFKit
import WebKit

/// Makes a PDF of an artifact.
@MainActor enum ArtifactPdf {
    /// The PDF of what is shown, or nil when it couldn't be made. `tab` is the
    /// name of its tab, when others are in the same file.
    static func made(of shown: ShownArtifact, tab: String? = nil, loader: ReadLoader) async
        -> Data?
    {
        switch shown.type {
        case .document:
            let html = DocumentPage.paper(
                of: shown.parts, look: shown.look, version: shown.version, tab: tab)
            return await paper(html, shown)
        case .sheet:
            // It shows the rows that its filters show.
            let html = SheetPage.text(of: shown.tables, look: shown.look, canWrite: false)
            return await paper(html, shown, .landscape)
        case .slides:
            guard let html = ArtifactPages.text(of: shown) else { return nil }
            return await slidesPdf(of: PageFonts.added(to: html, look: shown.look))
        case .whiteboard: return await BoardFiles.pdf(of: shown)
        case .page: return await page(shown, loader: loader)
        default: return nil
        }
    }

    /// One PDF of several tabs. Each begins on a page of its own, and the list
    /// beside the pages has their names.
    static func made(of tabs: [ShownArtifact], loader: ReadLoader) async -> Data? {
        let whole = PDFDocument(), names = PDFOutline()
        for shown in tabs {
            let name = shown.namedTab?.name ?? shown.artifact.title
            guard let data = await made(of: shown, tab: name, loader: loader),
                let part = PDFDocument(data: data), part.pageCount > 0
            else { return nil }
            let entry = PDFOutline()
            entry.label = name
            for number in 0..<part.pageCount {
                guard let page = part.page(at: number) else { return nil }
                whole.insert(page, at: whole.pageCount)
                if number == 0 { entry.destination = PDFDestination(page: page, at: .topLeft) }
            }
            names.insertChild(entry, at: names.numberOfChildren)
        }
        whole.outlineRoot = names
        return whole.dataRepresentation()
    }

    private static func paper(
        _ html: String, _ shown: ShownArtifact, _ way: NSPrintInfo.PaperOrientation = .portrait
    ) async -> Data? {
        await PaperFile.pdf(
            of: PageFonts.added(to: html, look: shown.look), on: shown.look.pageColor, way)
    }

    /// A page of another tab isn't on the screen, so it is opened where nobody
    /// sees it, with its rows.
    private static func page(_ shown: ShownArtifact, loader: ReadLoader) async -> Data? {
        guard let html = ArtifactPages.text(of: shown) else { return nil }
        let page = LoadedPage(
            html, of: shown.artifact.id, tab: shown.tab, version: shown.version,
            in: shown.rowsSheet, loader: loader, acts: nil)
        defer { page.walled.close() }
        guard await page.opensOutOfSight(size: CGSize(width: 900, height: 800)) else {
            return nil
        }
        return await page.pdf()
    }
}

extension CGPoint {
    /// Above any page, so that a reader goes to its top.
    fileprivate static let topLeft = CGPoint(x: 0, y: CGFloat(kPDFDestinationUnspecifiedValue))
}
