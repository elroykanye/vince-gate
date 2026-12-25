import { Component, computed, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatTabsModule } from '@angular/material/tabs';
import { MatDividerModule } from '@angular/material/divider';

interface Criterion {
  id: string;
  status: string;
}
interface Task {
  fixture_detail?: { title: string; criteria: Record<string, string> };
  id: string;
  label: string;
  state: string;
  criteria: Criterion[];
  gap_count: number | null;
  recorded_review: string | null;
  review_source: string;
  recorded_revision: string | null;
  revision_source: string;
  timestamp: string | null;
  timestamp_source: string;
}
interface Status {
  state: string;
  tasks: Task[];
  privacy: string;
}
interface Workspace {
  id: string;
  label: string;
}

@Component({
  selector: 'app-root',
  imports: [
    FormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    MatTabsModule,
    MatDividerModule,
  ],
  templateUrl: './app.html',
  styleUrl: './app.scss',
})
export class App {
  private requestSequence = 0;
  readonly workspaces = signal<Workspace[]>([]);
  readonly workspaceId = signal('');
  readonly loading = signal(true);
  readonly loadError = signal(false);
  readonly tasks = signal<Task[]>([]);
  readonly workspaceState = signal('ok');
  readonly selectedId = signal<string | null>(null);
  readonly query = signal('');
  readonly filter = signal('all');
  readonly showMobileDetail = signal(false);
  readonly filtered = computed(() => {
    const query = this.query().trim().toLowerCase();
    return this.tasks().filter(
      (task) =>
        (this.filter() === 'all' || task.state === this.filter()) &&
        (!query || task.id.toLowerCase().includes(query) ||
          (task.fixture_detail?.title.toLowerCase().includes(query) ?? false)),
    );
  });
  readonly selected = computed(
    () => this.tasks().find((task) => task.id === this.selectedId()) ?? null,
  );
  readonly counts = computed(() => ({
    total: this.tasks().length,
    incomplete: this.tasks().filter((task) => task.state === 'incomplete').length,
    resumable: this.tasks().filter((task) => task.state === 'resumable').length,
    errors: this.tasks().filter((task) => task.state === 'error').length,
  }));
  readonly ac = computed(
    () => this.selected()?.criteria.filter((item) => item.id.startsWith('AC-')) ?? [],
  );
  readonly dod = computed(
    () => this.selected()?.criteria.filter((item) => item.id.startsWith('DOD-')) ?? [],
  );
  readonly other = computed(
    () =>
      this.selected()?.criteria.filter(
        (item) => !item.id.startsWith('AC-') && !item.id.startsWith('DOD-'),
      ) ?? [],
  );

  constructor() {
    this.refresh();
  }
  async refresh(): Promise<void> {
    const request = ++this.requestSequence;
    this.loading.set(true);
    this.loadError.set(false);
    try {
      if (!this.workspaces().length) {
        const choices = await fetch('/api/workspaces', { cache: 'no-store' });
        if (!choices.ok) throw new Error('Unable to read workspace list');
        const data: { workspaces: Workspace[] } = await choices.json();
        if (!data.workspaces.length) throw new Error('No workspace selected');
        this.workspaces.set(data.workspaces);
        this.workspaceId.set(data.workspaces[0].id);
      }
      const selected = this.workspaceId();
      const response = await fetch('/api/status?workspace=' + encodeURIComponent(selected), {
        cache: 'no-store',
      });
      if (!response.ok) throw new Error('Unable to read status');
      const data: Status = await response.json();
      if (selected !== this.workspaceId()) return;
      this.workspaceState.set(data.state);
      this.tasks.set(data.tasks);
      if (!this.tasks().some((task) => task.id === this.selectedId())) this.selectedId.set(null);
    } catch {
      if (request === this.requestSequence) this.loadError.set(true);
    } finally {
      if (request === this.requestSequence) this.loading.set(false);
    }
  }
  changeWorkspace(id: string): void {
    this.workspaceId.set(id);
    this.selectedId.set(null);
    this.showMobileDetail.set(false);
    this.tasks.set([]);
    this.refresh();
  }
  select(task: Task): void {
    this.selectedId.set(task.id);
    this.showMobileDetail.set(true);
  }
  stateLabel(state: string): string {
    return (
      (
        { resumable: 'Resumable', incomplete: 'Incomplete', error: 'Unavailable' } as Record<
          string,
          string
        >
      )[state] ?? 'Unavailable'
    );
  }
  displayTitle(task: Task): string {
    return task.fixture_detail?.title ?? 'Task ' + this.shortId(task.id);
  }
  criterionText(task: Task, criterion: Criterion): string | null {
    return task.fixture_detail?.criteria[criterion.id] ?? null;
  }
  shortId(id: string): string {
    return id.slice(0, 8);
  }
  statusLabel(status: string): string {
    return (
      (
        {
          PROVEN: 'Proven',
          'NOT-PROVEN': 'Not proven',
          RED: 'Red',
          GREEN: 'Green',
          'TAMPER-PASSED': 'Tamper passed',
          BLOCKED: 'Blocked',
          UNAVAILABLE: 'Unavailable',
        } as Record<string, string>
      )[status] ?? 'Unavailable'
    );
  }
  shortRevision(rev: string | null): string {
    return rev ? rev.slice(0, 12) : 'Unavailable';
  }
}
