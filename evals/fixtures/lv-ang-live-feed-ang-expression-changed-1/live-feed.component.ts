import { AfterViewInit, Component, ElementRef, NgZone, OnDestroy, OnInit } from "@angular/core";
import { Subject, Subscription, concatMap, takeUntil } from "rxjs";
import { FeedEvent, FeedService } from "./feed.service";

/** Live feed: a stream of events pushed over a socket and read from the page in real time. */
@Component({
  selector: "app-live-feed",
  template: `
    <h2>{{ events.length }} events ({{ status }})</h2>
    <p>Idle for {{ idleSeconds }}s, scrolled {{ scrollTop }}px, {{ unread }} unread, {{ typing }} typing</p>
    <p>{{ rendered }} rendered, geolocation {{ place }}</p>
    <ul>
      <li *ngFor="let event of events">{{ event.at }}: {{ event.text }}</li>
    </ul>
  `,
})
export class LiveFeedComponent implements OnInit, AfterViewInit, OnDestroy {
  events: FeedEvent[] = [];
  status = "connecting";
  idleSeconds = 0;
  scrollTop = 0;
  unread = 0;
  typing = 0;
  rendered = 0;
  place = "unknown";
  private socket?: WebSocket;
  private presenceSub?: Subscription;
  private reactionSub?: Subscription;
  private readonly destroy$ = new Subject<void>();

  constructor(
    private readonly zone: NgZone,
    private readonly feed: FeedService,
    private readonly host: ElementRef<HTMLElement>,
  ) {}

  ngOnInit(): void {
    this.feed.unread$.pipe(takeUntil(this.destroy$)).subscribe((count) => {
      this.unread = count;
    });
    this.feed.typing$.pipe(takeUntil(this.destroy$)).subscribe((count) => {
      this.typing = count;
    });
    this.feed.replies$
      .pipe(
        concatMap((id) => this.feed.thread(id)),
        takeUntil(this.destroy$),
      )
      .subscribe((thread) => {
        this.events = [...this.events, ...thread];
      });
    this.presenceSub = this.feed.presence$.subscribe(() => {
      this.idleSeconds = 0;
    });
    this.reactionSub = this.feed.reactions$.subscribe((reaction) => {
      this.events = this.events.map((event) => (event.id === reaction.eventId ? { ...event, reaction } : event));
    });
    this.zone.runOutsideAngular(() => {
      this.socket = new WebSocket(this.feed.url);
      this.socket.onopen = () => {
        this.zone.run(() => {
          this.status = "live";
        });
      };
      this.socket.onmessage = (message) => {
        const event: FeedEvent = JSON.parse(message.data);
        this.zone.run(() => {
          this.events = [event, ...this.events].slice(0, 200);
        });
      };
      const idle = setInterval(() => {
        this.zone.run(() => {
          this.idleSeconds += 1;
        });
      }, 1000);
      this.destroy$.subscribe(() => clearInterval(idle));
    });
  }

  ngAfterViewInit(): void {
    const list = this.host.nativeElement.querySelector("ul");
    list?.addEventListener("scroll", () => {
      this.zone.run(() => {
        this.scrollTop = list.scrollTop;
      });
    });
    navigator.geolocation.getCurrentPosition((position) => {
      this.zone.run(() => {
        this.place = `${position.coords.latitude},${position.coords.longitude}`;
      });
    });
    this.host.nativeElement.dataset["ready"] = "true";
    this.rendered = this.events.length;
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
    this.presenceSub?.unsubscribe();
    this.reactionSub?.unsubscribe();
    this.socket?.close();
  }
}
