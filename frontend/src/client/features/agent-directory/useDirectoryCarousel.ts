import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { Ref } from 'vue'

interface DragGesture {
  id: number
  origin: number
  startPosition: number
  lastX: number
  lastTime: number
  speed: number
  moved: boolean
}

const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value))

export function useDirectoryCarousel(
  deck: Readonly<Ref<HTMLElement | null>>,
  glow: Readonly<Ref<HTMLElement | null>>,
  enabled: Readonly<Ref<boolean>>,
  agentIds: Readonly<Ref<readonly string[]>>,
  featuredAgentId: string,
) {
  const activeIndex = ref(0)
  let slides: HTMLElement[] = []
  let glows: HTMLElement[] = []
  let positions: number[] = []
  let step = 1
  let extent = 0
  let measuredWidth = 0
  let compact = false
  let inwardShift = 0
  let animationFrame = 0
  let paintFrame = 0
  let destination: number | undefined
  let pointer: DragGesture | undefined
  let suppressPointerClick = false
  let observer: ResizeObserver | undefined
  let reducedMotion: MediaQueryList | undefined

  function nearestIndex(position: number) {
    return positions.reduce((nearest, candidate, index) =>
      Math.abs(position - candidate) < Math.abs(position - positions[nearest]!) ? index : nearest, 0)
  }

  function paint() {
    paintFrame = 0
    const element = deck.value
    if (!enabled.value || !element || !positions.length) return
    // Scroll events can arrive before ResizeObserver reports the new track width.
    if (element.clientWidth !== measuredWidth) {
      measure()
      return
    }
    const position = element.scrollLeft
    const nearest = nearestIndex(position)

    for (const [index, slide] of slides.entries()) {
      const offset = clamp((positions[index]! - position) / step, -2, 2)
      const distance = Math.abs(offset)
      const emphasis = 1 - Math.min(distance, 1)
      slide.style.setProperty('--scale', String(1 - distance * (compact ? .075 : .09)))
      slide.style.setProperty('--angle', `${offset * (compact ? -6 : -11)}deg`)
      slide.style.setProperty('--shift', `${-offset * inwardShift}px`)
      slide.style.setProperty('--depth', `${distance * (compact ? 8 : 17)}px`)
      slide.style.setProperty('--visibility', String(1 - Math.min(distance, 1.2) * .23))
      slide.style.setProperty('--shadow-level', String(.055 + emphasis * .09))
      slide.style.setProperty('--edge', `${emphasis * 21}%`)
      slide.style.setProperty('--parallax', `${offset * -15}px`)
      slide.style.zIndex = String(Math.round(emphasis * 10))
      if (glows[index]) {
        glows[index].style.opacity = String(reducedMotion?.matches ? Number(index === nearest) : emphasis)
      }
    }
    activeIndex.value = nearest
  }

  function schedulePaint() {
    if (enabled.value && !paintFrame) paintFrame = requestAnimationFrame(paint)
  }

  function stopAnimation(keepControl = false) {
    cancelAnimationFrame(animationFrame)
    animationFrame = 0
    destination = undefined
    if (!keepControl && !pointer?.moved) deck.value?.classList.remove('is-controlled')
  }

  function interrupt() {
    suppressPointerClick = false
    stopAnimation()
  }

  function measure() {
    const element = deck.value
    if (!enabled.value || !element?.clientWidth || pointer?.moved) return
    const index = destination ?? activeIndex.value
    stopAnimation()
    const width = element.clientWidth
    measuredWidth = width
    compact = window.innerWidth <= 640
    inwardShift = compact ? 0 : clamp((width - 720) * .12, 0, 66)
    extent = element.scrollWidth - width
    slides = Array.from(element.children).filter(child => child instanceof HTMLElement)
    glows = Array.from(glow.value?.children ?? []).filter(child => child instanceof HTMLElement)
    positions = slides.map(slide => clamp(slide.offsetLeft + (slide.offsetWidth - width) / 2, 0, extent))
    step = Math.max(1, (positions[1] ?? 0) - (positions[0] ?? 0))
    element.scrollLeft = positions[index] ?? 0
    schedulePaint()
  }

  function moveTo(index: number, velocity = 0) {
    const element = deck.value
    if (!enabled.value || !element || !positions.length) return
    const selected = clamp(index, 0, positions.length - 1)
    const target = positions[selected]!
    stopAnimation(true)
    if (reducedMotion?.matches || Math.abs(target - element.scrollLeft) < 1) {
      element.scrollLeft = target
      element.classList.remove('is-controlled')
      schedulePaint()
      return
    }

    destination = selected
    element.classList.add('is-controlled')
    let position = element.scrollLeft
    let speed = clamp(velocity, -2.1, 2.1)
    let lastTime = performance.now()
    const started = lastTime

    function spring(now: number) {
      if (deck.value !== element || !element) return
      const elapsed = clamp(now - lastTime, 1, 24)
      lastTime = now
      // Short integration steps keep damping consistent across refresh rates.
      for (let remaining = elapsed; remaining > 0; remaining -= 4) {
        const dt = Math.min(4, remaining)
        speed += (target - position) * .00067 * dt
        speed *= Math.exp(-.044 * dt)
        position += speed * dt
        if (position < 0 || position > extent) {
          position = clamp(position, 0, extent)
          speed = 0
        }
      }
      element.scrollLeft = position
      schedulePaint()
      if ((Math.abs(position - target) < .7 && Math.abs(speed) < .035) || now - started > 820) {
        element.scrollLeft = target
        stopAnimation()
        return
      }
      animationFrame = requestAnimationFrame(spring)
    }

    animationFrame = requestAnimationFrame(spring)
  }

  function moveBy(delta: number) {
    moveTo((destination ?? activeIndex.value) + delta)
  }

  function startPointer(event: PointerEvent) {
    const element = deck.value
    if (!enabled.value || !element || positions.length < 2 || event.pointerType !== 'mouse' || event.button !== 0
        || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return
    interrupt()
    pointer = {
      id: event.pointerId, origin: event.clientX, startPosition: element.scrollLeft,
      lastX: event.clientX, lastTime: event.timeStamp, speed: 0, moved: false,
    }
  }

  function movePointer(event: PointerEvent) {
    const element = deck.value
    if (!element || !pointer || pointer.id !== event.pointerId) return
    if (!pointer.moved) {
      if (Math.abs(event.clientX - pointer.origin) < 6) return
      pointer.moved = true
      element.classList.add('is-controlled', 'is-dragging')
      element.setPointerCapture(event.pointerId)
    }
    event.preventDefault()
    const elapsed = Math.max(1, event.timeStamp - pointer.lastTime)
    const speed = clamp((pointer.lastX - event.clientX) / elapsed, -3, 3)
    pointer.speed = pointer.speed * .22 + speed * .78
    pointer.lastX = event.clientX
    pointer.lastTime = event.timeStamp
    element.scrollLeft = pointer.startPosition + pointer.origin - event.clientX
    schedulePaint()
  }

  function finishPointer(event: PointerEvent) {
    const element = deck.value
    if (!element || !pointer || pointer.id !== event.pointerId) return
    const gesture = pointer
    pointer = undefined
    element.classList.remove('is-dragging')
    if (!gesture.moved) return
    suppressPointerClick = true
    const speed = event.type === 'pointerup' && event.timeStamp - gesture.lastTime < 90 ? gesture.speed : 0
    moveTo(nearestIndex(element.scrollLeft + speed * 155), speed)
  }

  function onCardClick(index: number, event: MouseEvent) {
    if (!enabled.value || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
    if (suppressPointerClick && event.detail > 0) {
      suppressPointerClick = false
      event.preventDefault()
      return
    }
    if (!positions.length || event.detail === 0 || index === nearestIndex(deck.value?.scrollLeft ?? 0)) return
    event.preventDefault()
    moveTo(index)
  }

  function onKeydown(event: KeyboardEvent) {
    if (!enabled.value || agentIds.value.length < 2 || event.altKey || event.ctrlKey || event.metaKey) return
    if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      event.preventDefault()
      moveBy(event.key === 'ArrowLeft' ? -1 : 1)
    }
  }

  function preventNativeDrag(event: DragEvent) {
    if (enabled.value && agentIds.value.length > 1) event.preventDefault()
  }

  function onMotionPreferenceChange() {
    if (destination !== undefined) moveTo(destination)
    else schedulePaint()
  }

  watch([deck, enabled, agentIds], ([element, isCarousel, ids], [oldElement, , oldIds]) => {
    observer?.disconnect()
    const selectedId = oldIds?.[activeIndex.value]
    const selected = ids.indexOf(selectedId ?? featuredAgentId)
    activeIndex.value = selected >= 0 ? selected : Math.max(0, ids.indexOf(featuredAgentId))
    if (pointer && oldElement?.hasPointerCapture(pointer.id)) oldElement.releasePointerCapture(pointer.id)
    pointer = undefined
    oldElement?.classList.remove('is-dragging', 'is-controlled')
    interrupt()
    positions = []
    if (!isCarousel || !element) return
    observer?.observe(element)
    measure()
  }, { flush: 'post', immediate: true })

  onMounted(() => {
    reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)')
    reducedMotion?.addEventListener('change', onMotionPreferenceChange)
    if (typeof ResizeObserver !== 'undefined') {
      observer = new ResizeObserver(measure)
      if (enabled.value && deck.value) observer.observe(deck.value)
    }
    window.addEventListener('pointerup', finishPointer)
    window.addEventListener('pointercancel', finishPointer)
  })

  onBeforeUnmount(() => {
    stopAnimation()
    cancelAnimationFrame(paintFrame)
    observer?.disconnect()
    reducedMotion?.removeEventListener('change', onMotionPreferenceChange)
    window.removeEventListener('pointerup', finishPointer)
    window.removeEventListener('pointercancel', finishPointer)
  })

  return { activeIndex, schedulePaint, moveTo, moveBy, interrupt, startPointer, movePointer, finishPointer, onCardClick, onKeydown, preventNativeDrag }
}
