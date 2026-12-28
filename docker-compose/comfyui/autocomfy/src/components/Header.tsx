import { Link } from "@tanstack/react-router";
import { Home, Images, Menu, X } from "lucide-react";
import { Dialog as DialogPrimitive } from "radix-ui";
import { useState } from "react";
import {
  Dialog,
  DialogClose,
  DialogPortal,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";

export default function Header() {
  const [isOpen, setIsOpen] = useState(false);

  return (
    <Dialog open={isOpen} onOpenChange={setIsOpen}>
      <header className="p-4 flex items-center bg-gray-800 text-white shadow-lg">
        <DialogTrigger asChild>
          <button
            type="button"
            className="p-2 hover:bg-gray-700 rounded-lg transition-colors focus-visible:outline-2 focus-visible:outline-white"
            aria-label="Open menu"
          >
            <Menu size={24} />
          </button>
        </DialogTrigger>
        <h1 className="ml-4 text-xl font-semibold">
          <Link
            to="/"
            className="focus-visible:outline-2 focus-visible:outline-white"
          >
            AutoComfy
          </Link>
        </h1>
      </header>

      <DialogPortal>
        <DialogPrimitive.Content
          aria-modal="true"
          aria-describedby={undefined}
          className="fixed top-0 left-0 h-full w-80 bg-gray-900 text-white shadow-2xl z-50 duration-300 ease-in-out data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=open]:slide-in-from-left data-[state=closed]:slide-out-to-left flex flex-col"
        >
          <div className="flex items-center justify-between p-4 border-b border-gray-700">
            <DialogTitle className="text-xl font-bold">Navigation</DialogTitle>
            <DialogClose asChild>
              <button
                type="button"
                className="p-2 hover:bg-gray-800 rounded-lg transition-colors focus-visible:outline-2 focus-visible:outline-white"
                aria-label="Close menu"
              >
                <X size={24} />
              </button>
            </DialogClose>
          </div>

          <nav className="flex-1 p-4 overflow-y-auto">
            <Link
              to="/"
              onClick={() => setIsOpen(false)}
              className="flex items-center gap-3 p-3 rounded-lg hover:bg-gray-800 transition-colors mb-2 focus-visible:outline-2 focus-visible:outline-white"
              activeProps={{
                className:
                  "flex items-center gap-3 p-3 rounded-lg bg-cyan-700 hover:bg-cyan-800 transition-colors mb-2 focus-visible:outline-2 focus-visible:outline-white",
              }}
            >
              <Home size={20} />
              <span className="font-medium">Home</span>
            </Link>
            <Link
              to="/results"
              onClick={() => setIsOpen(false)}
              className="flex items-center gap-3 p-3 rounded-lg hover:bg-gray-800 transition-colors mb-2 focus-visible:outline-2 focus-visible:outline-white"
              activeProps={{
                className:
                  "flex items-center gap-3 p-3 rounded-lg bg-cyan-700 hover:bg-cyan-800 transition-colors mb-2 focus-visible:outline-2 focus-visible:outline-white",
              }}
            >
              <Images size={20} />
              <span className="font-medium">Results</span>
            </Link>
          </nav>
        </DialogPrimitive.Content>
      </DialogPortal>
    </Dialog>
  );
}
