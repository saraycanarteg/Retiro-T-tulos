import { useEffect, useId, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, BookOpen, X } from 'lucide-react';
import type { TourStep } from './tutorialSteps';
import './tutorial.css';

type Props = Readonly<{
  steps: TourStep[];
  initiallyOpen?: boolean;
  onNavigate?: (page?: string) => void;
  onOpenChange?: (open: boolean) => void;
}>;

function visibleTarget(selectors: string[]) {
  const dialog = document.querySelector<HTMLElement>('[aria-modal="true"]');
  const scope = dialog ?? document;
  for (const selector of selectors) {
    if (dialog?.matches(selector) && dialog.getClientRects().length) return dialog;
    const target = Array.from(scope.querySelectorAll<HTMLElement>(selector)).find(element => {
      const rect = element.getBoundingClientRect();
      return rect.width > 0 && rect.height > 0 && rect.right > 0 &&
        rect.left < window.innerWidth && getComputedStyle(element).visibility === 'visible';
    });
    if (target) return target;
  }
  return null;
}

export function Tutorial({ steps, initiallyOpen = false, onNavigate, onOpenChange }: Props) {
  const [index, setIndex] = useState<number | null>(initiallyOpen ? 0 : null);
  const [hasTarget, setHasTarget] = useState(true);
  const [panelAtTop, setPanelAtTop] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const panel = useRef<HTMLElement>(null);
  const headingId = useId();
  const panelId = useId();
  const open = index !== null;
  const current = index === null ? null : steps[index];

  function go(next: number) {
    onNavigate?.(steps[next].page);
    setIndex(next);
    if (!open) onOpenChange?.(true);
  }

  function close() {
    setIndex(null);
    onOpenChange?.(false);
    trigger.current?.focus({ preventScroll: true });
  }

  useEffect(() => {
    if (!current) return;
    title.current?.focus({ preventScroll: true });
    let highlighted: HTMLElement | null = null;
    let frame = 0;

    function position() {
      if (!highlighted) return;
      const rect = highlighted.getBoundingClientRect();
      const panelHeight = panel.current?.offsetHeight ?? 160;
      setPanelAtTop(rect.bottom > window.innerHeight - panelHeight - 80 && rect.top > panelHeight + 28);
    }

    function syncTarget() {
      if (!current) return;
      const target = visibleTarget(current.targets);
      setHasTarget(Boolean(target));
      if (target !== highlighted) {
        highlighted?.removeAttribute('data-tour-highlight');
        highlighted = target;
        if (target) {
          target.setAttribute('data-tour-highlight', '');
          const block = target.getBoundingClientRect().height > window.innerHeight / 2 ? 'start' : 'center';
          target.scrollIntoView({ block, inline: 'nearest' });
        } else {
          setPanelAtTop(false);
        }
      }
      position();
    }

    function schedule() {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(syncTarget);
    }

    const observer = new MutationObserver(schedule);
    observer.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['open', 'hidden', 'aria-hidden'] });
    window.addEventListener('resize', schedule);
    window.addEventListener('scroll', position, true);
    syncTarget();

    return () => {
      observer.disconnect();
      cancelAnimationFrame(frame);
      window.removeEventListener('resize', schedule);
      window.removeEventListener('scroll', position, true);
      highlighted?.removeAttribute('data-tour-highlight');
    };
  }, [current]);

  useEffect(() => {
    const shortcut = (event: KeyboardEvent) => {
      if (event.altKey && event.key.toLowerCase() === 't') {
        event.preventDefault();
        if (open) title.current?.focus({ preventScroll: true });
        else trigger.current?.focus({ preventScroll: true });
      }
      if (open && event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        close();
      }
    };
    document.addEventListener('keydown', shortcut, true);
    return () => document.removeEventListener('keydown', shortcut, true);
  }, [open, onOpenChange]);

  return <>
    <button type="button" className="tutorial-trigger" ref={trigger} aria-keyshortcuts="Alt+T"
      aria-expanded={open} aria-controls={open ? panelId : undefined}
      onClick={() => open ? title.current?.focus({ preventScroll: true }) : go(0)}>
      <BookOpen size={19} aria-hidden="true"/> Tutorial
    </button>
    {current && index !== null && <section ref={panel} id={panelId}
      className={`tutorial-panel${panelAtTop ? ' tutorial-panel-top' : ''}`} aria-labelledby={headingId}>
      <header className="tutorial-header">
        <span>Paso {index + 1} de {steps.length}</span>
        <button type="button" className="icon-button" aria-label="Cerrar tutorial" onClick={close}><X size={19}/></button>
      </header>
      <h2 ref={title} tabIndex={-1} id={headingId}>{current.title}</h2>
      <p>{current.text}</p>
      {!hasTarget && <p className="tutorial-hint">Este control no está visible en la vista actual. Puedes continuar con el recorrido.</p>}
      <div className="tutorial-actions">
        <button type="button" className="button button-outline" disabled={index === 0} onClick={() => go(index - 1)}><ArrowLeft size={16}/> Anterior</button>
        {index === steps.length - 1
          ? <button type="button" className="button button-primary" onClick={close}>Finalizar</button>
          : <button type="button" className="button button-primary" onClick={() => go(index + 1)}>Siguiente <ArrowRight size={16}/></button>}
      </div>
    </section>}
  </>;
}
