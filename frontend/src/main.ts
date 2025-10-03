import 'zone.js'; // Included with Angular CLI.
import { bootstrapApplication } from '@angular/platform-browser';
import { provideHttpClient, withFetch } from '@angular/common/http';
import { AppComponent } from './app/app.component';

bootstrapApplication(AppComponent, {
  providers: [
    provideHttpClient(withFetch()) // Habilitar la API fetch para HttpClient
  ]
}).catch((err) => console.error(err));
