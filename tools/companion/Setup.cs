using System;
using System.IO;
using System.IO.Compression;
using System.Diagnostics;
using System.Reflection;
using System.Windows.Forms;
using System.Security.Cryptography;

class Setup {
 const string Title="BFH Worker 1.4.171 r10 — Windows x64";
 static string Child(string dir,string name) {
  string dest=Path.GetFullPath(Path.Combine(dir,name));
  if(!dest.StartsWith(dir+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase))throw new InvalidDataException(name);
  return dest;
 }
 static void Extract(string dir){
  using(Stream data=Assembly.GetExecutingAssembly().GetManifestResourceStream("payload")){
   using(var sha=SHA256.Create()){
    if(BitConverter.ToString(sha.ComputeHash(data)).Replace("-","")!="HASH_HERE")throw new InvalidDataException("Архив повреждён.");
   }
   data.Position=0;
   using(var zip=new ZipArchive(data,ZipArchiveMode.Read)){
    foreach(var item in zip.Entries){
     string file=Child(dir,item.FullName);
     Directory.CreateDirectory(Path.GetDirectoryName(file));
     using(var dest=new FileStream(file,FileMode.CreateNew,FileAccess.Write))
     using(var input=item.Open())input.CopyTo(dest);
    }
   }
  }
  File.WriteAllText(Child(dir,"bfh-install.txt"),Title);
 }
 static void Link(string root,string desktop){
  string target=Child(root,@"BFH-Worker\BFH-Worker.exe");
  dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
  dynamic link=shell.CreateShortcut(Child(desktop,"Factorio - BFH Worker 171.lnk"));
  link.TargetPath=target; link.Arguments="--sync";link.WorkingDirectory=root;
  link.IconLocation=target+",0";link.Save();
 }
 [STAThread] static int Main(string[] args){
  bool test=args.Length==1 && args[0]=="--test";
  try{
   if(!Environment.Is64BitOperatingSystem)throw new Exception("Требуется 64-разрядная Windows.");
   string parent=test?Path.GetTempPath():Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
   string root=Path.Combine(parent,test?"BFH Test "+Guid.NewGuid().ToString("N"):"BFH-Worker-Preview171-r10");
   string desktop=test?root:Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
   if(!test && MessageBox.Show("Установить BFH Worker для Steam в папку\n"+root+"?\n\nНужны Factorio 2.1.7 или новее в ветке 2.1 и включённый Helmod 2.3.6 или новее.\n\nУстановщик создаст ярлык на рабочем столе. При первом запуске в обычную папку модов будет добавлен только Blueprint from Helmod 1.4.171. Другие моды не копируются.",Title,MessageBoxButtons.OKCancel,MessageBoxIcon.Information)!=DialogResult.OK)return 0;
   if(Directory.Exists(root)){
    if(!File.Exists(Child(root,"bfh-install.txt")) || File.ReadAllText(Child(root,"bfh-install.txt"))!=Title)throw new Exception("Папка занята. Установка отменена.");
    if(!test && MessageBox.Show("Эта версия уже установлена. Восстановить ярлык?",Title,MessageBoxButtons.YesNo)!=DialogResult.Yes)return 0;
   }else{
    string stage=root+"-"+Guid.NewGuid().ToString("N");
    Directory.CreateDirectory(stage);
    try{Extract(stage);Directory.Move(stage,root);}
    finally{if(Directory.Exists(stage))Directory.Delete(stage,true);}
   }
   Link(root,desktop);
   if(test){File.WriteAllText(Path.Combine(parent,"bfh-test-result.txt"),root);return 0;}
   MessageBox.Show("Готово. Запускайте игру через ярлык «Factorio - BFH Worker 171».\n\nИспользуется стандартная папка модов. Для генерации откройте Ctrl+B.",Title);
   return 0;
  }catch(Exception e){
   if(test)File.WriteAllText(Path.Combine(Path.GetTempPath(),"bfh-test-result.txt"),e.ToString());
   else MessageBox.Show(e.Message,Title,MessageBoxButtons.OK,MessageBoxIcon.Error);
   return 1;
  }
 }
}





