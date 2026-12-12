import { AfterViewInit, Component, ElementRef, Input, NgZone, OnDestroy, OnInit, ViewChild } from "@angular/core";
import { Subject, Subscription, mergeMap, takeUntil } from "rxjs";
import { Chart, MetricsService, Point } from "./metrics.service";

/** Chart widget: a live metric chart with a threshold line, zoom controls and an export action. */
@Component({
  selector: "app-chart-widget",
  template: `
    <canvas #canvas></canvas>
    <p>{{ points.length }} points, latest {{ latest }}, threshold {{ threshold }}</p>
    <p>{{ rangeLabel }}; {{ hovered ?? "no point hovered" }}; {{ exportState }}</p>
    <p>{{ alertCount }} alerts, {{ annotations.length }} notes</p>
    <p *ngIf="loaded">Chart ready ({{ pixelRatio }}x)</p>
  `,
})
export class ChartWidgetComponent implements OnInit, AfterViewInit, OnDestroy {
  @Input() metric = "";
  @ViewChild("canvas") canvas!: ElementRef<HTMLCanvasElement>;
  points: Point[] = [];
  latest = 0;
  threshold = 0;
  hovered: string | null = null;
  exportState = "idle";
  rangeLabel = "";
  loaded = false;
  alertCount = 0;
  annotations: string[] = [];
  pixelRatio = 1;
  private chart?: Chart;
  private resizeSub?: Subscription;
  private annotationSub?: Subscription;
  private readonly destroy$ = new Subject<void>();

  constructor(
    private readonly zone: NgZone,
    private readonly metrics: MetricsService,
  ) {}

  ngOnInit(): void {
    this.metrics.points$(this.metric).pipe(takeUntil(this.destroy$)).subscribe((points) => {
      this.points = points;
      this.latest = points[points.length - 1]?.value ?? 0;
      this.chart?.update(points);
    });
    this.metrics.threshold$.pipe(takeUntil(this.destroy$)).subscribe((threshold) => {
      this.threshold = threshold;
      this.chart?.setThreshold(threshold);
    });
    this.metrics.range$
      .pipe(
        mergeMap((range) => this.metrics.window(this.metric, range)),
        takeUntil(this.destroy$),
      )
      .subscribe((window) => {
        this.rangeLabel = `${window.from} to ${window.to}`;
      });
    this.metrics.alerts$.pipe(takeUntil(this.destroy$)).subscribe((count) => {
      this.alertCount = count;
    });
    this.annotationSub = this.metrics.annotations$.subscribe((note) => {
      this.annotations = [...this.annotations, note];
    });
    this.resizeSub = this.metrics.resize$.subscribe(() => this.chart?.resize());
  }

  ngAfterViewInit(): void {
    this.zone.runOutsideAngular(() => {
      this.chart = new Chart(this.canvas.nativeElement, { responsive: false });
      this.chart.on("hover", (label) => {
        this.zone.run(() => {
          this.hovered = label;
        });
      });
      this.chart.on("zoom", (range) => {
        this.zone.run(() => {
          this.rangeLabel = range.label;
        });
      });
      this.chart.on("ready", () => {
        this.zone.run(() => {
          this.loaded = true;
        });
      });
    });
    this.canvas.nativeElement.classList.add("chart");
    this.pixelRatio = window.devicePixelRatio;
  }

  exportPng(): void {
    this.exportState = "exporting";
    this.canvas.nativeElement.toBlob((blob) => {
      this.zone.run(() => {
        this.exportState = blob ? "done" : "failed";
      });
    });
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
    this.resizeSub?.unsubscribe();
    this.annotationSub?.unsubscribe();
    this.chart?.destroy();
  }
}
