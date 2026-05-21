import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger, DialogFooter } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { UserPlus, Trash2 } from "lucide-react";
import { toast } from "sonner";

const ROLES = ["doctor","nurse","receptionist","pharmacist","insurance","lab_tech","hospital_admin"];

export default function StaffManagement() {
  const [staff, setStaff] = useState([]);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ username:"", password:"", name:"", email:"", role:"doctor", department:"", on_duty:true });
  const [filter, setFilter] = useState("all");

  const load = () => api.get("/staff").then((r) => setStaff(r.data));
  useEffect(() => { load(); }, []);

  const submit = async () => {
    try { await api.post("/staff", form); toast.success("Staff added"); setOpen(false); load(); }
    catch (e) { toast.error(e.response?.data?.detail || "Failed"); }
  };
  const remove = async (uid) => {
    if (!window.confirm("Delete this user?")) return;
    try { await api.delete(`/staff/${uid}`); toast.success("Deleted"); load(); }
    catch (e) { toast.error(e.response?.data?.detail || "Failed"); }
  };

  const filtered = filter === "all" ? staff : staff.filter((s) => s.role === filter);

  return (
    <div className="space-y-6 fade-up" data-testid="staff-page">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="font-outfit text-3xl font-semibold tracking-tight text-slate-900">Staff Management</h1>
          <p className="text-sm text-slate-500 mt-1">{filtered.length} of {staff.length} staff</p>
        </div>
        <div className="flex gap-2">
          <Select value={filter} onValueChange={setFilter}>
            <SelectTrigger className="w-44" data-testid="filter-role"><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value="all">All roles</SelectItem>{ROLES.map(r=><SelectItem key={r} value={r}>{r}</SelectItem>)}</SelectContent>
          </Select>
          <Dialog open={open} onOpenChange={setOpen}>
            <DialogTrigger asChild><Button className="bg-teal-700 hover:bg-teal-800 text-white" data-testid="add-staff-btn"><UserPlus className="w-4 h-4 mr-2" /> Add Staff</Button></DialogTrigger>
            <DialogContent className="max-w-lg">
              <DialogHeader><DialogTitle>New Staff Member</DialogTitle></DialogHeader>
              <div className="grid grid-cols-2 gap-3">
                <div><Label>Username</Label><Input value={form.username} onChange={(e)=>setForm({...form,username:e.target.value})} /></div>
                <div><Label>Password</Label><Input type="password" value={form.password} onChange={(e)=>setForm({...form,password:e.target.value})} /></div>
                <div className="col-span-2"><Label>Full Name</Label><Input value={form.name} onChange={(e)=>setForm({...form,name:e.target.value})} /></div>
                <div className="col-span-2"><Label>Email</Label><Input value={form.email} onChange={(e)=>setForm({...form,email:e.target.value})} /></div>
                <div><Label>Role</Label>
                  <Select value={form.role} onValueChange={(v)=>setForm({...form,role:v})}><SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>{ROLES.map(r=><SelectItem key={r} value={r}>{r}</SelectItem>)}</SelectContent></Select>
                </div>
                <div><Label>Department</Label><Input value={form.department} onChange={(e)=>setForm({...form,department:e.target.value})} /></div>
              </div>
              <DialogFooter><Button onClick={submit} className="bg-teal-700 hover:bg-teal-800 text-white">Save</Button></DialogFooter>
            </DialogContent>
          </Dialog>
        </div>
      </div>

      <Card className="p-5 bg-white">
        <div className="overflow-x-auto">
          <table className="w-full text-sm" data-testid="staff-table">
            <thead><tr className="text-left text-xs uppercase tracking-widest text-slate-500 border-b border-slate-200">
              <th className="py-3 pr-4 font-semibold">Username</th><th className="py-3 pr-4 font-semibold">Name</th><th className="py-3 pr-4 font-semibold">Role</th><th className="py-3 pr-4 font-semibold">Email</th><th className="py-3 pr-4 font-semibold">Hospital</th><th></th>
            </tr></thead>
            <tbody>{filtered.map((s) => (
              <tr key={s.id} className="border-b border-slate-100 hover:bg-slate-50">
                <td className="py-3 pr-4 font-mono text-xs">{s.username}</td>
                <td className="py-3 pr-4 font-medium text-slate-900">{s.name}</td>
                <td className="py-3 pr-4"><Badge variant="outline" className="bg-teal-50 text-teal-700 border-teal-200">{s.role}</Badge></td>
                <td className="py-3 pr-4 text-slate-600">{s.email}</td>
                <td className="py-3 pr-4 font-mono text-xs text-slate-500">{s.hospital_id}</td>
                <td className="py-3 pr-4"><Button size="icon" variant="ghost" onClick={()=>remove(s.id)}><Trash2 className="w-3.5 h-3.5 text-rose-600" /></Button></td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
