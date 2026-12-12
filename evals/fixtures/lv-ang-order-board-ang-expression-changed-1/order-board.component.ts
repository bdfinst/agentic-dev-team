import {
  AfterViewInit,
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  ElementRef,
  OnDestroy,
  OnInit,
} from "@angular/core";
import { Subject, Subscription, interval, switchMap, takeUntil } from "rxjs";
import { Order, OrderService } from "./order.service";

/** Order board: the open orders of a shop, with a status filter and a live alert count. */
@Component({
  selector: "app-order-board",
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <h2>{{ orders.length }} orders ({{ filters.status }})</h2>
    <p>{{ alertCount }} alerts, {{ lowStock }} low stock, refreshed {{ refreshCount }} times</p>
    <p>Showing {{ visibleCount }} of {{ orders.length }}</p>
    <ul>
      <li *ngFor="let order of orders" (click)="select(order.id)">{{ order.id }}: {{ order.total }}</li>
    </ul>
  `,
})
export class OrderBoardComponent implements OnInit, AfterViewInit, OnDestroy {
  orders: Order[] = [];
  filters = { status: "open", owner: "" };
  read: Record<string, boolean> = {};
  selectedId: string | null = null;
  alertCount = 0;
  lowStock = 0;
  refreshCount = 0;
  visibleCount = 0;
  detail: Order | null = null;
  private readonly destroy$ = new Subject<void>();
  private alertSub?: Subscription;
  private detailSub?: Subscription;

  constructor(
    private readonly orderService: OrderService,
    private readonly cdr: ChangeDetectorRef,
    private readonly host: ElementRef<HTMLElement>,
  ) {}

  ngOnInit(): void {
    this.orderService.orders$.pipe(takeUntil(this.destroy$)).subscribe((orders) => {
      this.orders = orders;
      this.cdr.markForCheck();
    });
    this.orderService.stock$.pipe(takeUntil(this.destroy$)).subscribe((low) => {
      this.lowStock = low;
      this.cdr.markForCheck();
    });
    this.orderService.audit$.pipe(takeUntil(this.destroy$)).subscribe((entry) => {
      console.info("order audit", entry);
    });
    interval(30000)
      .pipe(takeUntil(this.destroy$))
      .subscribe(() => {
        this.refreshCount += 1;
        this.orderService.refresh(this.filters.status);
        this.cdr.markForCheck();
      });
    this.orderService.filters$
      .pipe(
        switchMap((filters) => this.orderService.search(filters)),
        takeUntil(this.destroy$),
      )
      .subscribe((orders) => {
        this.orders = orders;
        this.cdr.markForCheck();
      });
    this.alertSub = this.orderService.alerts$.subscribe((count) => {
      this.alertCount = count;
      this.cdr.markForCheck();
    });
  }

  ngAfterViewInit(): void {
    this.host.nativeElement.scrollTop = 0;
    this.visibleCount = this.orders.length;
  }

  select(id: string): void {
    this.selectedId = id;
    this.detailSub?.unsubscribe();
    this.detailSub = this.orderService.detail$(id).subscribe((order) => {
      this.detail = order;
      this.cdr.markForCheck();
    });
  }

  addOrder(order: Order): void {
    this.orders = [...this.orders, order];
    this.cdr.markForCheck();
  }

  removeOrder(id: string): void {
    this.orders = this.orders.filter((order) => order.id !== id);
    this.cdr.markForCheck();
  }

  markRead(id: string): void {
    this.read = { ...this.read, [id]: true };
    this.cdr.markForCheck();
  }

  setStatus(status: string): void {
    this.filters = { ...this.filters, status };
    this.cdr.markForCheck();
    this.orderService.setFilters(this.filters);
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
    this.alertSub?.unsubscribe();
    this.detailSub?.unsubscribe();
  }
}
