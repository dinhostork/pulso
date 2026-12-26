import type { ReadingEvent } from "@/api/types";
import type { DeliveryQueue } from "@/features/delivery/queue";
import { secureUuid } from "@/features/impressions/ids";

import { READING_POLICY_VERSION } from "./policy";
import { ReadingTimer } from "./timer";

export interface ReadingTrackerDeps {
  queue: DeliveryQueue<ReadingEvent>;
  now?: () => number;
  uuid?: () => string;
}

/** `detail` shows the Story's facts; `sources` lists its publications. */
export type ReadingScreen = "detail" | "sources";

interface Session {
  readonly id: string;
  /** The queue refuses events of an earlier account, whatever happens here. */
  readonly epoch: number;
  readonly timer: ReadingTimer;
  readonly sources: Set<string>;
  opened: boolean;
  /** Set when collection stopped: nothing of this session may be reported any more. */
  discarded: boolean;
}

/** The mounted screens of one Story, and the reading session they share. */
interface Reading {
  readonly storyId: string;
  readonly screens: Set<{ kind: ReadingScreen; shown: boolean }>;
  session: Session | null;
}

/** One mounted Story or sources screen. */
export interface ReadingView {
  /** True while the screen is focused, has its content and may be reported. */
  setShown(shown: boolean): void;
  interact(): void;
  /**
   * Call it when the reader presses a publication, and its result once the
   * browser took it: by then the app is often in the background and the session
   * closed, but the event still belongs to that session.
   */
  source(articleId: string): () => void;
  /** The screen is gone. The last one of a Story ends its reading session. */
  release(): void;
}

/**
 * Reading sessions. One covers the detail and sources screens of one Story, from
 * the first moment one is shown until the last one closes or the app goes to
 * the background. It reports at most one open, one read and one event for each
 * source. Reading never waits on it, and any failure here only loses events.
 */
export class ReadingTracker {
  private readonly readings = new Map<string, Reading>();
  private foreground = false;
  private readonly now: () => number;
  private readonly uuid: () => string;

  constructor(private readonly deps: ReadingTrackerDeps) {
    this.now = deps.now ?? (() => Date.now());
    this.uuid = deps.uuid ?? secureUuid;
  }

  view(storyId: string, kind: ReadingScreen): ReadingView {
    const reading: Reading = this.readings.get(storyId) ?? {
      storyId,
      screens: new Set(),
      session: null,
    };
    const screen = { kind, shown: false };
    reading.screens.add(screen);
    this.readings.set(storyId, reading);
    return {
      setShown: (shown) => {
        screen.shown = shown;
        this.sync(reading);
      },
      interact: () => reading.session?.timer.interact(this.now()),
      source: (articleId) => {
        const session = reading.session;
        return () => this.reportSource(reading, session, articleId);
      },
      release: () => {
        reading.screens.delete(screen);
        this.sync(reading);
        if (reading.screens.size > 0) return;
        this.readings.delete(storyId);
        this.close(reading);
        this.deps.queue.flushNow();
      },
    };
  }

  /**
   * `inactive` only stops the clock. `background` ends every session and sends
   * at once, because the system may end the app without telling it; coming back
   * starts a new session for the Story on screen.
   */
  setAppState(state: string): void {
    this.foreground = state === "active";
    for (const reading of this.readings.values()) {
      this.sync(reading);
      if (state === "background") this.close(reading);
    }
    if (state === "background") this.deps.queue.flushNow();
  }

  /** Collection stopped or the account changed: open sessions are forgotten, not reported. */
  discard(): void {
    for (const reading of this.readings.values()) {
      for (const screen of reading.screens) screen.shown = false;
      if (reading.session) reading.session.discarded = true;
      reading.session = null;
    }
  }

  private sync(reading: Reading): void {
    const shown = this.foreground ? [...reading.screens].filter((screen) => screen.shown) : [];
    const running = shown.length > 0;
    if (running && reading.session === null) reading.session = this.start();
    reading.session?.timer.setRunning(running, this.now());
    if (shown.some(({ kind }) => kind === "detail")) this.reportOpen(reading);
  }

  private start(): Session | null {
    const id = this.newId();
    if (id === null) return null;
    return {
      id,
      epoch: this.deps.queue.currentEpoch(),
      timer: new ReadingTimer(),
      sources: new Set(),
      opened: false,
      discarded: false,
    };
  }

  private close(reading: Reading): void {
    const { session } = reading;
    if (session === null) return;
    reading.session = null;
    const duration_bucket = session.timer.bucket(this.now());
    this.report(reading, session, { kind: "STORY_READ", duration_bucket, article_id: null });
  }

  private reportOpen(reading: Reading): void {
    const { session } = reading;
    if (session === null || session.opened) return;
    session.opened = true;
    this.report(reading, session, {
      kind: "STORY_OPENED",
      duration_bucket: null,
      article_id: null,
    });
  }

  private reportSource(reading: Reading, session: Session | null, articleId: string): void {
    if (session === null || session.sources.has(articleId)) return;
    session.sources.add(articleId);
    this.report(reading, session, {
      kind: "SOURCE_OPENED",
      duration_bucket: null,
      article_id: articleId,
    });
    if (!this.foreground) this.deps.queue.flushNow();
  }

  private report(
    { storyId }: Reading,
    session: Session,
    fact:
      | { kind: "STORY_OPENED"; duration_bucket: null; article_id: null }
      | {
          kind: "STORY_READ";
          duration_bucket: ReturnType<ReadingTimer["bucket"]>;
          article_id: null;
        }
      | { kind: "SOURCE_OPENED"; duration_bucket: null; article_id: string },
  ): void {
    const event_id = session.discarded ? null : this.newId();
    if (event_id === null) return;
    this.deps.queue.enqueue(
      {
        event_id,
        story_id: storyId,
        reading_session_id: session.id,
        policy_version: READING_POLICY_VERSION,
        occurred_at: new Date(this.now()).toISOString(),
        ...fact,
      },
      session.epoch,
    );
  }

  /** Without a secure generator there is no event; there is no weaker fallback. */
  private newId(): string | null {
    try {
      return this.uuid();
    } catch {
      return null;
    }
  }
}
