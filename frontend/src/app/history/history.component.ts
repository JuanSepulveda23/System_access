// src/app/history/history.component.ts
import { Component } from '@angular/core';
import { CommonModule, DatePipe } from '@angular/common';
import { MatTableModule } from '@angular/material/table';
import { MatIconModule } from '@angular/material/icon';

interface LogEntry {
  timestamp: Date;
  type: 'identify' | 'register';
  name: string;
  status: 'success' | 'failure';
}

@Component({
  selector: 'app-history',
  standalone: true,
  imports: [CommonModule, MatTableModule, MatIconModule, DatePipe],
  templateUrl: './history.component.html',
  styleUrls: ['./history.component.scss']
})
export class HistoryComponent {
  logs: LogEntry[] = []; // Llena con data de backend o localStorage
  displayedColumns: string[] = ['timestamp', 'type', 'name', 'status'];

  addLog(entry: LogEntry) {
    this.logs.push(entry);
  }
}