import {
  AfterViewInit,
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  ElementRef,
  Input,
  OnDestroy,
  OnInit,
  ViewChild,
} from "@angular/core";
import { FormControl } from "@angular/forms";
import { Subscription, debounceTime, distinctUntilChanged, mergeMap, switchMap } from "rxjs";
import { Ticket, TicketService } from "./ticket.service";

/** Ticket queue: a searchable list of support tickets with assignment and a per-agent workload. */
@Component({
  selector: "app-ticket-queue",
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <input #searchBox [formControl]="search" placeholder="Search tickets" />
    <p>{{ tickets.length }} tickets, {{ assignedToMe }} assigned to you, {{ breached }} past SLA, {{ online }} agents online</p>
    <ul>
      <li *ngFor="let ticket of tickets">{{ ticket.title }} ({{ ticket.assignee ?? "unassigned" }})</li>
    </ul>
    <p *ngIf="error">{{ error }}</p>
  `,
})
export class TicketQueueComponent implements OnInit, AfterViewInit, OnDestroy {
  @Input() queueId = "";
  @ViewChild("searchBox") searchBox!: ElementRef<HTMLInputElement>;
  search = new FormControl("", { nonNullable: true });
  tickets: Ticket[] = [];
  workload: Record<string, number> = {};
  assignedToMe = 0;
  breached = 0;
  online = 0;
  error: string | null = null;
  private readonly subscriptions = new Subscription();
  private bulkSub?: Subscription;

  constructor(
    private readonly ticketService: TicketService,
    private readonly cdr: ChangeDetectorRef,
  ) {}

  ngOnInit(): void {
    this.subscriptions.add(
      this.search.valueChanges
        .pipe(debounceTime(250), distinctUntilChanged(), switchMap((term) => this.ticketService.search(this.queueId, term)))
        .subscribe((tickets) => {
          this.tickets = tickets;
          this.cdr.markForCheck();
        }),
    );
    this.subscriptions.add(
      this.ticketService.assignments$.subscribe((assignments) => {
        this.workload = assignments;
        this.assignedToMe = assignments["me"] ?? 0;
        this.cdr.markForCheck();
      }),
    );
    this.subscriptions.add(
      this.ticketService.errors$.subscribe((message) => {
        this.error = message;
        this.cdr.markForCheck();
      }),
    );
    this.subscriptions.add(
      this.ticketService.sla$.subscribe((count) => {
        this.breached = count;
        this.cdr.markForCheck();
      }),
    );
    this.subscriptions.add(
      this.ticketService.presence$.subscribe((count) => {
        this.online = count;
        this.cdr.markForCheck();
      }),
    );
    this.bulkSub = this.ticketService.bulkUpdates$
      .pipe(mergeMap((ids) => this.ticketService.reload(ids)))
      .subscribe((reloaded) => {
        this.tickets = this.tickets.map((ticket) => reloaded.find((r) => r.id === ticket.id) ?? ticket);
        this.cdr.markForCheck();
      });
  }

  ngAfterViewInit(): void {
    this.searchBox.nativeElement.focus();
    this.assignedToMe = this.tickets.length;
  }

  assign(ticket: Ticket, agent: string): void {
    this.ticketService.assign(ticket.id, agent).subscribe((updated) => {
      this.tickets = this.tickets.map((t) => (t.id === updated.id ? updated : t));
      this.workload = { ...this.workload, [agent]: (this.workload[agent] ?? 0) + 1 };
      this.cdr.markForCheck();
    });
  }

  close(ticket: Ticket): void {
    this.tickets = this.tickets.filter((t) => t.id !== ticket.id);
    this.cdr.markForCheck();
  }

  addTicket(ticket: Ticket): void {
    this.tickets = [ticket, ...this.tickets];
    this.cdr.markForCheck();
  }

  clearError(): void {
    this.error = null;
    this.cdr.markForCheck();
  }

  ngOnDestroy(): void {
    this.subscriptions.unsubscribe();
    this.bulkSub?.unsubscribe();
  }
}
