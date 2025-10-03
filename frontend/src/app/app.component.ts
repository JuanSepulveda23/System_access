// src/app/app.component.ts
import { Component } from '@angular/core';
import { MatCardModule } from '@angular/material/card';
import { MatToolbarModule } from '@angular/material/toolbar';
import { MatTableModule } from '@angular/material/table';
import { MatIconModule } from '@angular/material/icon';
import { WebcamCaptureComponent } from './components/webcam-capture/webcam-capture.component';

@Component({
  selector: 'app-root',
  templateUrl: './app.component.html',
  styleUrls: ['./app.component.scss'],
  standalone: true, // Mantenlo (o agrégalo si no está)
  imports: [
    MatCardModule,
    MatToolbarModule,
    MatTableModule,
    MatIconModule,
    WebcamCaptureComponent // Importa el componente de historial|
  ],
})
export class AppComponent {
  title = 'Sistema de Reconocimiento Facial Avanzado';
  logs: any[] = []; // Tus logs de historial (rellena con data)
  
}