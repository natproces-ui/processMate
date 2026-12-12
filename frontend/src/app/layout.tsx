// app/layout.tsx
// Root layout MINIMAL — html + body uniquement.
// AUCUN header, AUCUN footer ici.
// Chaque route group définit son propre shell complet.

import type { Metadata } from "next";
import { IBM_Plex_Sans, IBM_Plex_Mono } from "next/font/google";
import "./globals.css";
import { AuthProvider } from "@/context/AuthContext";

// Police de l'application : IBM Plex Sans (logiciel d'entreprise), servie avec le site (aucun appel extérieur à l'usage)
const sans = IBM_Plex_Sans({ subsets: ["latin"], weight: ["400", "500", "600", "700"], variable: "--font-pm-sans", display: "swap" });
const mono = IBM_Plex_Mono({ subsets: ["latin"], weight: ["400", "500"], variable: "--font-pm-mono", display: "swap" });

export const metadata: Metadata = {
  title: "ProcessMate",
  description: "ProcessMate – Automatisez votre documentation technique",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="fr" className={`${sans.variable} ${mono.variable}`}>
      <body className="bg-white text-gray-900 font-sans antialiased">
        <AuthProvider>
          {children}
        </AuthProvider>
      </body>
    </html>
  );
}
