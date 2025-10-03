// src/app/api.service.ts
import { Injectable } from '@angular/core';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { Observable, throwError} from 'rxjs';
import { catchError } from 'rxjs/operators';
import { environment } from '../environments/environment';


interface IdentifyResponse {
  ok: boolean;
  match?: boolean;
  name?: string;
  score?: number;
  threshold?: number;
  error?: string;
}

export interface RegisterResponse {
  ok: boolean;
  registered?: boolean;
  name?: string;
  age?: number;
  error?: string;
}

@Injectable({
  providedIn: 'root'
})
export class ApiService {
  private apiUrl = environment.apiUrl; // 'http://localhost:8000/api' – con proxy, llama /api/identify

  constructor(private http: HttpClient) {}

  identify(frames: Blob[]): Observable<IdentifyResponse> {
    if (frames.length !== 30) {
      console.warn(`Advertencia: Solo ${frames.length} frames enviados (se esperan 30)`); // Debug local
    }
    const formData = new FormData();
    frames.forEach((frame, index) => {
      formData.append(`photo${index}`, frame, `photo${index}.jpg`);
    });
    console.log(`Enviando ${frames.length} frames a ${this.apiUrl}/identify`);
    return this.http.post<IdentifyResponse>(`${this.apiUrl}/identify`, formData).pipe(
      catchError(err => {
        console.error('Error en identify:', err); // Log completo del error
        return throwError(() => new Error(err.error?.error || 'Error desconocido'));
      })
    );
  }

  register(name: string, age: number, frames: Blob[]): Observable<RegisterResponse> {
    
    const formData = new FormData();
    formData.append('name', name);
    formData.append('age', age .toString());
    
    frames.forEach((frame) => {
      formData.append('photos', frame, 'photo.jpg');
    });
    
    console.log(`Enviando registro para ${name} (${age}) con ${frames.length} frames a ${this.apiUrl}/register`);
    
    return this.http.post<RegisterResponse>(`${this.apiUrl}/register`, formData).pipe(
      catchError(err => {
        console.error('Error en register:', err); // Log completo
        return throwError(() => new Error(err.error?.error || 'Error desconocido'));
      })
    );
  }
}