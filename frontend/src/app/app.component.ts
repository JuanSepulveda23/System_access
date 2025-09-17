// frontend/src/app/app.component.ts
import { C, W } from '@angular/cdk/keycodes';
import { CommonModule } from '@angular/common';
import { Component } from '@angular/core';
import { MatToolbarModule } from '@angular/material/toolbar';
import { WebcamCapture } from './webcam-capture/webcam-capture';
import { WebcamCaptureComponent } from './webcam-capture/webcam-capture.component';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [CommonModule, MatToolbarModule,WebcamCaptureComponent],
  templateUrl: './app.component.html',
  styleUrls: ['./app.component.scss']
})
export class AppComponent {
  title = 'Sistema de Reconocimiento Facial Avanzado';
}