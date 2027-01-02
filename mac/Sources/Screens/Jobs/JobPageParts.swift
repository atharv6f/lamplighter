// The parts of a job's page where the owner put them, each with a handle at its
// left: six dots that show under the pointer. A drag of the handle moves the part,
// and a line shows where it would land. A press opens what else can be done: move it
// by a press, rename it, take it off the page. VoiceOver meets the handle as a button
// with the same menu.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// What the handles of one page share: where its parts are drawn, and which of them
/// is dragged, renamed or has its menu open.
@MainActor @Observable final class JobPartsDesk {
    /// The part under the pointer's drag, and how far it was dragged.
    fileprivate var drag: (part: JobPart, by: CGSize)?
    /// Where it would land.
    fileprivate var place: JobPartPlace?
    /// Whether the press that is on is a drag. The handle follows the pointer, so its
    /// button takes the end of a drag for a press of its own.
    @ObservationIgnored fileprivate var pressIsDrag = false
    /// The part whose menu is open.
    fileprivate var menu: JobPart?
    /// The part whose heading is being changed.
    fileprivate var naming: JobPart?
    /// Read only as a drag goes on, so a page that scrolls is not drawn again.
    @ObservationIgnored fileprivate var frames = JobPageFrames()

    /// A page with no menu open, or the one of `part`, as a picture shows it.
    init(menuOf part: JobPart? = nil) { menu = part }

    fileprivate func drags(
        _ part: JobPart, by distance: CGSize, at pointer: CGPoint, in layout: JobLayout
    ) {
        menu = nil
        pressIsDrag = true
        drag = (part, distance)
        place = jobPartPlace(of: part, at: pointer, in: layout, frames: frames)
    }

    /// Ends the drag, and gives the place the part was let go over.
    fileprivate func letGo() -> JobPartPlace? {
        defer {
            drag = nil
            place = nil
            // The button may hear of the same mouse-up only after this.
            Task { pressIsDrag = false }
        }
        return place
    }
}

/// One page's parts as they are drawn, and what changing them does.
@MainActor struct JobPartsOnPage {
    /// The layout, and the job it is of.
    let drawn: JobPageDrawn
    /// The parts that say something now.
    let shown: Set<JobPart>
    let arranging: JobArranging
    let desk: JobPartsDesk

    /// The parts of a side that are drawn, from the top down.
    func parts(_ side: JobPageSide) -> [JobPart] { drawn.layout[side].filter(shown.contains) }

    /// Whether the headline stands first, where a page's title does.
    var opensWithTheHeadline: Bool { parts(.top).first == .headline }

    fileprivate func move(_ part: JobPart, to place: JobPartPlace) {
        // Let go where it stood, it has not moved, though parts that say nothing
        // now may stand between.
        let moved = drawn.layout.moving(part, to: place)
        guard
            JobPageSide.allCases.contains(where: { side in
                moved[side].filter(shown.contains) != parts(side)
            })
        else { return }
        change(to: moved, saying: JobArrangedWords.moved(drawn.layout.name(of: part)))
    }

    fileprivate func takeOff(_ part: JobPart) {
        change(
            to: drawn.layout.takingOff(part),
            saying: JobArrangedWords.off(drawn.layout.name(of: part)))
    }

    fileprivate func name(_ part: JobPart, _ name: String) {
        change(to: drawn.layout.naming(part, name), saying: JobArrangedWords.renamed)
    }

    private func change(to layout: JobLayout, saying said: JobsLine) {
        Task { await arranging.change(from: drawn, to: layout, saying: said) }
    }
}

/// The parts under the title: those over the whole width, then the two columns, or
/// one over the other where the window is narrow.
struct JobPageParts<Part: View>: View {
    let page: JobPartsOnPage
    @ViewBuilder let part: (JobPart) -> Part
    @State private var isNarrow = false

    var body: some View {
        let top = page.parts(.top).dropFirst(page.opensWithTheHeadline ? 1 : 0)
        ForEach(Array(top), id: \.rawValue) { framed($0) }
        let layout =
            isNarrow
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: Space.page))
            : AnyLayout(HStackLayout(alignment: .top, spacing: Space.page))
        layout {
            column(.left)
            column(.right)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .overlay(alignment: .top) {
            if page.desk.place == JobPartPlace(.top, before: nil) { LandsHere() }
        }
        // Under this each column would hold only a few words to a line.
        .onGeometryChange(for: Bool.self) {
            $0.size.width < 600
        } action: {
            isNarrow = $0
        }
    }

    private func column(_ side: JobPageSide) -> some View {
        VStack(alignment: .leading, spacing: Space.parts) {
            ForEach(page.parts(side), id: \.rawValue) { framed($0) }
            if page.desk.place == JobPartPlace(side, before: nil) {
                LandsHere().padding(.top, -Space.cards)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .onGeometryChange(for: CGRect.self) {
            $0.frame(in: .global)
        } action: {
            page.desk.frames.columns[side] = $0
        }
    }

    private func framed(_ one: JobPart) -> some View {
        JobPartFrame(part: one, page: page) { part(one) }
    }
}

/// Where a dragged part would land.
private struct LandsHere: View {
    var body: some View {
        Capsule().fill(Palette.teal).frame(height: 3)
            .allowsHitTesting(false)
            .accessibilityHidden(true)
    }
}

/// One part with its handle.
struct JobPartFrame<Content: View>: View {
    let part: JobPart
    let page: JobPartsOnPage
    @ViewBuilder let content: Content
    @State private var pointedAt = false

    /// How far left of the part its handle stands.
    private let room: CGFloat = 26

    private var isDragged: Bool { page.desk.drag?.part == part }

    var body: some View {
        inside
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.leading, room)
            .contentShape(Rectangle())
            .overlay(alignment: .topLeading) {
                if page.arranging.saving != nil { handle }
            }
            .onHover { pointedAt = $0 }
            .padding(.leading, -room)
            .overlay(alignment: .top) {
                if page.desk.place?.before == part, page.desk.place != nil {
                    LandsHere().offset(y: -Space.inCard)
                }
            }
            .onGeometryChange(for: CGRect.self) {
                $0.frame(in: .global)
            } action: {
                page.desk.frames.parts[part] = $0
            }
            .onDisappear { page.desk.frames.parts[part] = nil }
            .offset(isDragged ? page.desk.drag?.by ?? .zero : .zero)
            .opacity(isDragged ? 0.7 : 1)
            .zIndex(isDragged ? 1 : 0)
    }

    @ViewBuilder private var inside: some View {
        if page.desk.naming == part {
            JobPartNameField(name: page.drawn.layout.nameToChange(of: part)) { name in
                page.desk.naming = nil
                if let name { page.name(part, name) }
            }
        }
        content
    }

    /// It is nearly unseen while the pointer is elsewhere, and not wholly: VoiceOver
    /// and the keyboard pass over what can't be seen at all.
    private var handle: some View {
        let isOpen = page.desk.menu == part
        return Button {
            guard !page.desk.pressIsDrag else { return }
            page.desk.menu = isOpen ? nil : part
        } label: {
            SixDots().frame(width: 22, height: 26)
        }
        .buttonStyle(.press(.mark(radius: Radius.small)))
        .simultaneousGesture(dragging)
        .menuOverPage(isOpen: isOpen, edge: .leading) { menu }
        .accessibilityLabel(
            Text(
                AttributedString(JobPartWords.moveOrChange.text + " ")
                    + JobsLineView.drawn(page.drawn.layout.name(of: part)))
        )
        .opacity(pointedAt || isOpen || isDragged ? 1 : 0.02)
        .disabled(!page.arranging.mayChange)
    }

    private var dragging: some Gesture {
        DragGesture(minimumDistance: 6, coordinateSpace: .global)
            .onChanged { pointer in
                page.desk.drags(
                    part, by: pointer.translation, at: pointer.location, in: page.drawn.layout)
            }
            .onEnded { _ in
                if let place = page.desk.letGo() { page.move(part, to: place) }
            }
    }

    private var menu: some View {
        let menu = jobPartMenu(part, in: page.drawn.layout, shown: page.shown)
        return PageMenu(close: { page.desk.menu = nil }) {
            ForEach(menu.moves, id: \.words.text) { move in
                entry(move.words) { page.move(part, to: move.to) }
            }
            if menu.mayBeNamed { entry(JobPartWords.rename) { page.desk.naming = part } }
            if menu.mayGo { entry(JobPartWords.takeOff) { page.takeOff(part) } }
        }
    }

    private func entry(_ words: AppWords, action: @escaping () -> Void) -> some View {
        MenuEntry(words) {
            page.desk.menu = nil
            action()
        }
    }
}

/// The mark of a thing that can be dragged.
private struct SixDots: View {
    var body: some View {
        HStack(spacing: Space.inControl) {
            ForEach(0..<2, id: \.self) { _ in
                VStack(spacing: Space.inControl) {
                    ForEach(0..<3, id: \.self) { _ in Circle().frame(width: 3, height: 3) }
                }
            }
        }
        .foregroundStyle(Palette.ink3)
        .contentShape(Rectangle())
    }
}

/// The field a heading is changed in. Return saves it, and so does going on
/// elsewhere. Escape leaves it as it was.
private struct JobPartNameField: View {
    @State private var typed: String
    @FocusState private var typing: Bool
    /// Takes the name, or nil when the owner changed nothing.
    private let done: (String?) -> Void

    init(name: String, done: @escaping (String?) -> Void) {
        _typed = State(initialValue: name)
        self.done = done
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            TextField(text: $typed) { Text(verbatim: JobPartWords.name.text) }
                .labelsHidden()
                .fieldLook()
                .frame(maxWidth: 260)
                .accessibilityLabel(Text(verbatim: JobPartWords.name.text))
                .focused($typing)
                .takesTheKeyboard($typing)
                // The box at the foot would take the keys.
                .takesTheKeyboardFromTheComposer()
                .onSubmit { done(typed) }
                .onChange(of: typing) { was, _ in if was { done(typed) } }
                .onExitCommand { done(nil) }
            Phrase(JobPartWords.nameHint, .note)
        }
        .padding(.bottom, Space.related)
    }
}

/// Over the box: what was just done with the page or the job, with its Undo. It goes
/// by itself once there was time to read it.
struct JobChangedLine: View {
    let done: JobsLine?
    let mayUndo: Bool
    let undo: () -> Void
    let wasRead: () -> Void

    var body: some View {
        if let done {
            ComposerNote {
                JobsLineView(done, role: .itemDetail)
            } actions: {
                TextLink(JobArrangedWords.undo, action: undo).disabled(!mayUndo)
            }
            .task(id: done) {
                guard (try? await Task.sleep(for: .seconds(12))) != nil else { return }
                wasRead()
            }
        }
    }
}
