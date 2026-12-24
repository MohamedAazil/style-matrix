import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { errorMessage } from "@/lib/apiError";
import { cn } from "@/lib/utils";
import type { BodyPhoto } from "@/lib/vision/types";
import { Camera, Link2, Loader2, Star, Trash2, UserRound } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { deleteImageFromSupabase, uploadImageToSupabase } from "../../../helper";

/** The user's full-body photos: pick one for the try-on, add or remove photos. */
export default function BodyPhotos({
  photos,
  selectedId,
  onSelect,
  onChange,
}: {
  photos: BodyPhoto[];
  selectedId: number | null;
  onSelect: (id: number) => void;
  onChange: (photos: BodyPhoto[]) => void;
}) {
  const { apiJson } = useApi();
  const { showToast } = useToast();
  const fileRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const [linkOpen, setLinkOpen] = useState(false);
  const [link, setLink] = useState("");

  const save = async (imageUrl: string) => {
    const photo = await apiJson<BodyPhoto>("/vision/body-photos", "POST", { image_url: imageUrl, make_default: true });
    onChange([photo, ...photos.map((p) => ({ ...p, is_default: false }))]);
    onSelect(photo.id);
    showToast("Photo added. It's now your default for try-ons.");
  };

  const upload = async (file: File | undefined) => {
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      showToast("That file isn't an image.", { isError: true });
      return;
    }
    setUploading(true);
    try {
      const url = await uploadImageToSupabase(file, "body-photos");
      await save(url);
    } catch (error) {
      showToast(errorMessage(error, "Couldn't upload the photo."), { isError: true });
    } finally {
      setUploading(false);
    }
  };

  const addLink = async (event: FormEvent) => {
    event.preventDefault();
    setUploading(true);
    try {
      await save(link.trim());
      setLinkOpen(false);
      setLink("");
    } catch (error) {
      showToast(errorMessage(error, "Couldn't add that link."), { isError: true });
    } finally {
      setUploading(false);
    }
  };

  const makeDefault = async (photo: BodyPhoto) => {
    const previous = photos;
    onChange(photos.map((p) => ({ ...p, is_default: p.id === photo.id })));
    try {
      await apiJson(`/vision/body-photos/${photo.id}/default`, "POST");
    } catch (error) {
      onChange(previous);
      showToast(errorMessage(error), { isError: true });
    }
  };

  const remove = async (photo: BodyPhoto) => {
    const previous = photos;
    const rest = photos.filter((p) => p.id !== photo.id);
    if (photo.is_default && rest.length > 0) rest[0] = { ...rest[0], is_default: true };
    onChange(rest);
    if (selectedId === photo.id && rest.length > 0) onSelect(rest[0].id);
    try {
      await apiJson(`/vision/body-photos/${photo.id}`, "DELETE");
      // The photo sits in a public bucket, so remove the file too (only our own uploads)
      void deleteImageFromSupabase(photo.image_url);
    } catch (error) {
      onChange(previous);
      showToast(errorMessage(error, "Couldn't delete the photo."), { isError: true });
    }
  };

  return (
    <div>
      <input
        ref={fileRef}
        type="file"
        accept="image/*"
        capture="user"
        className="hidden"
        onChange={(event) => {
          upload(event.target.files?.[0]);
          event.target.value = "";
        }}
      />
      <div className="-mx-1 flex gap-3 overflow-x-auto px-1 pb-2">
        {photos.map((photo) => (
          <div key={photo.id} className="group relative shrink-0">
            <button
              type="button"
              onClick={() => onSelect(photo.id)}
              aria-pressed={selectedId === photo.id}
              aria-label={`Use photo${photo.is_default ? " (default)" : ""}`}
              className={cn(
                "block h-32 w-24 overflow-hidden rounded-xl border-2 bg-muted transition-all",
                selectedId === photo.id ? "border-indigo-400 ring-2 ring-indigo-400/30" : "border-transparent opacity-80 hover:opacity-100"
              )}
            >
              <img loading="lazy" decoding="async" src={photo.image_url} alt="" className="h-full w-full object-cover" />
            </button>
            {photo.is_default && (
              <span className="absolute left-1.5 top-1.5 rounded-full bg-black/70 px-1.5 py-0.5 text-[10px] font-medium text-white">Default</span>
            )}
            <div className="absolute inset-x-1 bottom-1 flex justify-end gap-1 opacity-100 transition-opacity md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100">
              {!photo.is_default && (
                <button
                  type="button"
                  onClick={() => makeDefault(photo)}
                  aria-label="Make default"
                  className="rounded-md bg-black/70 p-1 text-white hover:bg-black"
                >
                  <Star className="size-3.5" />
                </button>
              )}
              <button
                type="button"
                onClick={() => remove(photo)}
                aria-label="Delete photo"
                className="rounded-md bg-black/70 p-1 text-white hover:bg-red-600"
              >
                <Trash2 className="size-3.5" />
              </button>
            </div>
          </div>
        ))}

        <button
          type="button"
          onClick={() => fileRef.current?.click()}
          disabled={uploading}
          className="flex h-32 w-24 shrink-0 flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed text-xs text-muted-foreground transition-colors hover:border-indigo-400 hover:text-foreground disabled:opacity-60"
        >
          {uploading ? <Loader2 className="size-5 animate-spin" /> : photos.length ? <Camera className="size-5" /> : <UserRound className="size-6" />}
          {uploading ? "Uploading..." : "Add photo"}
        </button>
      </div>
      <button
        type="button"
        onClick={() => setLinkOpen(true)}
        className="mt-1 inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
      >
        <Link2 className="size-3" /> Use an image link instead
      </button>

      <Dialog open={linkOpen} onOpenChange={setLinkOpen}>
        <DialogContent>
          <form onSubmit={addLink}>
            <DialogHeader>
              <DialogTitle>Add a photo by link</DialogTitle>
              <DialogDescription>A full-body photo, facing the camera, in good light. The link must start with https://</DialogDescription>
            </DialogHeader>
            <Label htmlFor="body-photo-link" className="sr-only">Image link</Label>
            <Input
              id="body-photo-link"
              type="url"
              inputMode="url"
              placeholder="https://..."
              value={link}
              onChange={(event) => setLink(event.target.value)}
              required
              pattern="https://.*"
            />
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setLinkOpen(false)}>Cancel</Button>
              <Button type="submit" disabled={uploading || !link.trim()}>
                {uploading && <Loader2 className="animate-spin" />} Add photo
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
