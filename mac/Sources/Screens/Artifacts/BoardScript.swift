// The app's own script in a whiteboard's page: it moves a box under the
// mouse and says where it was let go, and puts a new drawing in place.

/// The app's own script for a whiteboard.
enum BoardScript {
    static let name = "whiteboard"

    /// While a box moves, its arrows are plain lines to it. The app draws
    /// them properly once the box is let go.
    @MainActor static func script(heard: @escaping @MainActor (String) -> Void) -> PageScript {
        PageScript(name: name, source: source, heard: heard)
    }

    /// Every element it takes from the page is one the app drew.
    static let source = """
        // The box that is held: its elements, where its middle was, and where
        // the mouse took it.
        let held = null

        const board = () => document.getElementById('board')
        const rectOf = box => {
            const rect = box.querySelector('rect')
            const [x, y, width, height] =
                ['x', 'y', 'width', 'height'].map(name => Number(rect.getAttribute(name)))
            return {x: x + width / 2, y: y + height / 2, width, height}
        }
        const boxOf = key => [...board().querySelectorAll('.box')].find(
            box => box.dataset.key === key)
        // The mouse in the drawing's own measure, whatever its size on screen.
        const at = event => new DOMPoint(event.clientX, event.clientY)
            .matrixTransform(board().getScreenCTM().inverse())

        // Where the line from the middle of a box to a point leaves the box.
        const edge = (box, to) => {
            const [x, y] = [to.x - box.x, to.y - box.y]
            const share = Math.min(
                box.width / 2 / Math.max(Math.abs(x), 0.01),
                box.height / 2 / Math.max(Math.abs(y), 0.01), 1)
            return `${box.x + x * share} ${box.y + y * share}`
        }

        const grab = (box, event) => {
            const key = box.dataset.key
            const arrows = [...board().querySelectorAll('.arrow')]
                .filter(arrow => [arrow.dataset.from, arrow.dataset.to].includes(key))
                .map(arrow => {
                    const isFrom = arrow.dataset.from === key
                    const other = boxOf(isFrom ? arrow.dataset.to : arrow.dataset.from)
                    return {arrow, isFrom, other: rectOf(other)}
                })
            held = {box, arrows, rect: rectOf(box), from: at(event), moved: false}
        }

        const move = event => {
            const now = at(event)
            const [x, y] = [now.x - held.from.x, now.y - held.from.y]
            // A press that shakes a little is not a drag.
            if (!held.moved && Math.hypot(x, y) < 4) return
            // Drawn last, so it passes over the others.
            if (!held.moved) held.box.parentNode.append(held.box)
            held.moved = true
            const rect = {...held.rect, x: held.rect.x + x, y: held.rect.y + y}
            held.now = rect
            held.box.setAttribute('transform', `translate(${x} ${y})`)
            for (const {arrow, isFrom, other} of held.arrows) {
                const [start, end] = isFrom ? [rect, other] : [other, rect]
                arrow.querySelector('path').setAttribute(
                    'd', `M${edge(start, end)}L${edge(end, start)}`)
                for (const words of arrow.querySelectorAll('rect, text')) words.remove()
            }
        }

        const letGo = () => {
            const {box, moved, now} = held
            held = null
            if (moved) say(JSON.stringify({moved: box.dataset.part, x: now.x, y: now.y}))
        }

        addEventListener('mousedown', event => {
            if (!event.isTrusted || event.button !== 0 || held) return
            const box = event.target.closest('#board .box')
            if (!box) return
            // Or the words the mouse passes would be selected.
            event.preventDefault()
            grab(box, event)
        }, true)
        addEventListener('mousemove', event => {
            if (!event.isTrusted || !held) return
            // The button was let go where the page couldn't see it.
            if (event.buttons & 1) move(event); else letGo()
        }, true)
        addEventListener('mouseup', event => {
            if (event.isTrusted && event.button === 0 && held) letGo()
        }, true)
        addEventListener('keydown', event => {
            if (!event.isTrusted || event.key !== 'Escape' || !held) return
            held = null
            say('{}')
        }, true)
        addEventListener('DOMContentLoaded', () => say('{}'))

        return {
            // Puts another drawing in place, and keeps where the page is
            // scrolled to. The text is the app's own, with every word of the
            // board escaped, as the page's first text was.
            draw: text => {
                held = null
                const drawn = new DOMParser().parseFromString(text, 'text/html')
                document.querySelector('style').replaceWith(drawn.querySelector('style'))
                document.querySelector('main').replaceWith(drawn.querySelector('main'))
            },
        }
        """
}
